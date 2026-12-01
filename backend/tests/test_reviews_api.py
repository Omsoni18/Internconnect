from datetime import timedelta

from django.utils import timezone

from applications.models import Application
from companies.models import Review, ReviewReport

from .helpers import BaseTestCase


class ReviewTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.company = self.make_company()
        self.slug = self.company.company_profile.slug
        self.listing = self.make_internship(self.company)
        self.student = self.make_student()
        resume = self.add_resume(self.student)
        self.app = Application.objects.create(student=self.student.student_profile, internship=self.listing,
                                              resume=resume, status="selected")

    def post(self, **kw):
        d = {"rating": 4, "title": "Good mentors", "body": "Weekly 1:1s and real projects.",
             "mentorship": 5, "pay_transparency": 3}
        d.update(kw)
        return self.client.post(self.url(f"/companies/{self.slug}/reviews/"), d, format="json")

    def test_eligibility_one_per_company_and_association(self):
        outsider = self.make_student("x@example.com", "Ravi")
        self.login(outsider)
        self.assertEqual(self.post().status_code, 400)  # never applied
        self.login(self.make_company("hr@b.in", "B"))
        self.assertEqual(self.post().status_code, 400)  # companies can't review
        self.login(self.student)
        r = self.post()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["association"], "selected")
        self.assertEqual(r.json()["categories"]["mentorship"], 5)
        self.assertEqual(self.post().status_code, 400)  # duplicate
        self.assertEqual(self.post(rating=6).status_code, 400)

    def test_summary_sort_filters_and_helpful(self):
        self.login(self.student)
        self.post(rating=5, mentorship=4)
        other = self.make_student("b@example.com", "Neha")
        Application.objects.create(student=other.student_profile, internship=self.listing,
                                   resume=self.add_resume(other), status="applied")
        self.login(other)
        self.post(rating=2, mentorship=2, title="Slow process", body="Took a month to hear back.")
        data = self.client.get(self.url(f"/companies/{self.slug}/reviews/")).json()
        s = data["summary"]
        self.assertEqual((s["average"], s["count"], s["distribution"]["5"], s["distribution"]["2"]), (3.5, 2, 1, 1))
        self.assertEqual(next(c for c in s["categories"] if c["key"] == "mentorship")["average"], 3.0)
        self.assertEqual([r["rating"] for r in self.client.get(self.url(f"/companies/{self.slug}/reviews/?sort=lowest")).json()["results"]], [2, 5])
        self.assertEqual(self.client.get(self.url(f"/companies/{self.slug}/reviews/?stars=5")).json()["count"], 1)
        self.assertEqual(self.client.get(self.url(f"/companies/{self.slug}/reviews/?experience=selected")).json()["count"], 1)
        five = Review.objects.get(rating=5)
        r = self.client.post(self.url(f"/reviews/{five.id}/helpful/"))
        self.assertEqual(r.json(), {"voted": True, "helpful_count": 1})
        self.assertEqual(self.client.get(self.url(f"/companies/{self.slug}/reviews/?sort=helpful")).json()["results"][0]["rating"], 5)
        self.assertEqual(self.client.post(self.url(f"/reviews/{five.id}/helpful/")).json()["voted"], False)
        mine = Review.objects.get(rating=2)
        self.assertEqual(self.client.post(self.url(f"/reviews/{mine.id}/helpful/")).status_code, 400)  # own review

    def test_edit_window_and_delete(self):
        self.login(self.student)
        rid = self.post().json()["id"]
        r = self.client.patch(self.url(f"/reviews/{rid}/"), {"rating": 5}, format="json")
        self.assertEqual((r.status_code, r.json()["rating"]), (200, 5))
        self.assertIsNotNone(r.json()["edited_at"])
        Review.objects.filter(pk=rid).update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(self.client.patch(self.url(f"/reviews/{rid}/"), {"rating": 1}, format="json").status_code, 403)
        self.login(self.make_student("z@example.com", "Z"))
        self.assertEqual(self.client.delete(self.url(f"/reviews/{rid}/")).status_code, 403)
        self.login(self.student)
        self.assertEqual(self.client.delete(self.url(f"/reviews/{rid}/")).status_code, 204)

    def test_company_reply(self):
        self.login(self.student)
        rid = self.post().json()["id"]
        self.login(self.make_company("hr@rival.in", "Rival"))
        self.assertEqual(self.client.put(self.url(f"/reviews/{rid}/response/"), {"body": "Hi"}, format="json").status_code, 403)
        self.login(self.company)
        r = self.client.put(self.url(f"/reviews/{rid}/response/"), {"body": "Thanks Asha!"}, format="json")
        self.assertEqual((r.status_code, r.json()["response"]["body"]), (200, "Thanks Asha!"))
        self.client.put(self.url(f"/reviews/{rid}/response/"), {"body": "Thanks again!"}, format="json")
        self.assertEqual(self.client.get(self.url(f"/companies/{self.slug}/reviews/")).json()["results"][0]["response"]["body"], "Thanks again!")

    def test_reports_auto_hide_and_admin_moderation(self):
        self.login(self.student)
        rid = self.post().json()["id"]
        for i in range(3):
            self.login(self.make_student(f"r{i}@example.com", f"R{i}"))
            self.assertEqual(self.client.post(self.url(f"/reviews/{rid}/report/"), {"reason": "fake"}, format="json").status_code, 201)
        self.assertEqual(self.client.post(self.url(f"/reviews/{rid}/report/"), {"reason": "fake"}, format="json").status_code, 400)
        self.assertFalse(Review.objects.get(pk=rid).is_visible)
        self.assertEqual(self.client.get(self.url(f"/companies/{self.slug}/reviews/")).json()["count"], 0)
        self.login(self.make_admin())
        rows = self.client.get(self.url("/admin/reviews/")).json()["results"]
        self.assertEqual((len(rows), rows[0]["open_reports"]), (1, 3))
        r = self.client.post(self.url(f"/admin/reviews/{rid}/moderate/"), {"action": "restore"}, format="json")
        self.assertTrue(r.json()["is_visible"])
        self.assertEqual(ReviewReport.objects.filter(status="dismissed").count(), 3)
        self.assertEqual(self.client.post(self.url(f"/admin/reviews/{rid}/moderate/"), {"action": "hide"}, format="json").status_code, 400)
        r = self.client.post(self.url(f"/admin/reviews/{rid}/moderate/"), {"action": "hide", "note": "Not a real experience"}, format="json")
        self.assertFalse(r.json()["is_visible"])
