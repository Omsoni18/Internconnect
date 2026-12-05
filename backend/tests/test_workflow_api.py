"""Full recruitment workflow through the API: verify -> post -> apply -> review -> interview -> select."""
from datetime import timedelta

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from applications.models import Application
from companies.models import CompanyVerification
from internships.models import Internship
from interviews.models import Interview
from notifications.models import Notification
from students.models import Resume

from .helpers import MINIMAL_PDF, BaseTestCase, pdf_upload


def listing(cat_id, city_id, **kw):
    d = {"title": "Marketing Intern", "category": cat_id, "description": "Grow our brand.", "work_mode": "onsite",
         "city": city_id, "internship_type": "full_time", "is_paid": True, "stipend_min": 5000, "stipend_max": 8000,
         "duration_months": 2, "openings": 2, "qualification": "any", "experience": "fresher",
         "deadline": (timezone.localdate() + timedelta(days=10)).isoformat(), "skills": ["SEO", "Canva"]}
    d.update(kw)
    return d


class CompanyTests(BaseTestCase):
    def test_unverified_company_creates_draft_only(self):
        self.login(self.make_company(verified=False))
        r = self.client.post(self.url("/company/internships/"), {**listing(self.cat_it.pk, self.mumbai.pk),
                                                                  "publish": True})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["status"], "draft")
        self.assertEqual(r.json()["skills"], ["Canva", "SEO"])
        r = self.client.post(self.url(f"/company/internships/{r.json()['id']}/publish/"))
        self.assertEqual(r.status_code, 403)

    def test_publish_edit_close_delete(self):
        self.login(self.make_company())
        r = self.client.post(self.url("/company/internships/"), {**listing(self.cat_it.pk, self.mumbai.pk),
                                                                  "publish": True})
        pk = r.json()["id"]
        self.assertTrue(Internship.objects.get(pk=pk).is_live)
        r = self.client.patch(self.url(f"/company/internships/{pk}/"), {"title": "Brand Intern", "is_paid": False})
        self.assertEqual(r.json()["title"], "Brand Intern")
        self.assertEqual(r.json()["stipend_max"], 0)
        r = self.client.post(self.url(f"/company/internships/{pk}/close/"))
        self.assertEqual(r.json()["status"], "closed")
        self.assertEqual(self.client.delete(self.url(f"/company/internships/{pk}/")).status_code, 204)

    def test_validation(self):
        self.login(self.make_company())
        r = self.client.post(self.url("/company/internships/"),
                             listing(self.cat_it.pk, None))
        self.assertEqual(r.status_code, 400)
        self.assertIn("city", r.json())
        r = self.client.post(self.url("/company/internships/"),
                             listing(self.cat_it.pk, self.mumbai.pk, stipend_min=9000, stipend_max=1000))
        self.assertIn("stipend_max", r.json())
        r = self.client.post(self.url("/company/internships/"), listing(self.cat_it.pk, self.mumbai.pk,
                                                                         deadline="2000-01-01"))
        self.assertIn("deadline", r.json())

    def test_cannot_touch_other_companys_listing(self):
        owner, other = self.make_company(), self.make_company(email="x@y.in", name="Other")
        obj = self.make_internship(owner)
        self.login(other)
        self.assertEqual(self.client.patch(self.url(f"/company/internships/{obj.pk}/"), {"title": "x"}).status_code, 404)

    def test_verification_flow(self):
        company, admin = self.make_company(verified=False), self.make_admin()
        self.login(company)
        r = self.client.post(self.url("/company/verifications/"), {
            "legal_name": "Acme Labs Pvt Ltd", "document_type": "gst", "gstin": "27aapfu0939f1zv",
            "official_email": "hr@acme.in", "document": pdf_upload("gst.pdf")}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["pending"])
        r = self.client.post(self.url("/company/verifications/"), {
            "legal_name": "x", "document_type": "other", "official_email": "a@gmail.com",
            "document": pdf_upload("d.pdf")}, format="multipart")
        self.assertEqual(r.status_code, 400)
        v = CompanyVerification.objects.get()
        self.assertEqual(v.gstin, "27AAPFU0939F1ZV")
        self.assertTrue(Notification.objects.filter(recipient=admin, kind="verification").exists())

        self.login(admin)
        r = self.client.get(self.url(f"/admin/verifications/{v.pk}/document/"))
        self.assertEqual(b"".join(r.streaming_content), MINIMAL_PDF)
        r = self.client.post(self.url(f"/admin/verifications/{v.pk}/"), {"decision": "reject"})
        self.assertEqual(r.status_code, 400)  # notes required
        r = self.client.post(self.url(f"/admin/verifications/{v.pk}/"), {"decision": "approve"})
        self.assertEqual(r.json()["status"], "approved")
        company.company_profile.refresh_from_db()
        self.assertTrue(company.company_profile.is_verified)

    def test_profile_and_logo(self):
        company = self.make_company()
        self.login(company)
        r = self.client.patch(self.url("/company/profile/"), {"tagline": "We build", "city": self.pune.pk})
        self.assertEqual(r.json()["city_name"], "Pune, Maharashtra")
        from io import BytesIO

        from PIL import Image

        buf = BytesIO()
        Image.new("RGB", (64, 64), "navy").save(buf, "PNG")
        r = self.client.post(self.url("/company/profile/logo/"),
                             {"logo": SimpleUploadedFile("logo.png", buf.getvalue(), "image/png")}, format="multipart")
        self.assertTrue(r.json()["logo"].startswith("/media/companies/logos/"))
        self.assertEqual(self.client.get(self.url("/company/dashboard/")).status_code, 200)
        self.logout()
        pub = self.client.get(self.url(f"/companies/{company.company_profile.slug}/")).json()
        self.assertNotIn("contact_phone", pub)


class WorkflowTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.company = self.make_company()
        self.student = self.make_student()
        self.internship = self.make_internship(self.company)

    def upload_resume(self, **kw):
        self.login(self.student)
        return self.client.post(self.url("/student/resumes/"), {"title": "Main CV", "file": pdf_upload(), **kw},
                                format="multipart")

    def test_resume_validation(self):
        self.login(self.student)
        fake = SimpleUploadedFile("evil.pdf", b"MZ\x90\x00 an exe", content_type="application/pdf")
        r = self.client.post(self.url("/student/resumes/"), {"title": "x", "file": fake}, format="multipart")
        self.assertEqual(r.status_code, 400)
        mismatch = SimpleUploadedFile("cv.docx", MINIMAL_PDF, content_type="application/pdf")
        r = self.client.post(self.url("/student/resumes/"), {"title": "x", "file": mismatch}, format="multipart")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Resume.objects.exists())

    def test_full_workflow(self):
        r = self.upload_resume()
        self.assertEqual(r.status_code, 201, r.content)
        resume_id = r.json()["id"]
        self.assertTrue(r.json()["is_default"])

        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(self.url("/applications/"), {"internship": str(self.internship.pk),
                                                               "resume": resume_id, "cover_letter": "I love data"})
        self.assertEqual(r.status_code, 201, r.content)
        app_id = r.json()["id"]
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://app.example.com/company/applications/", mail.outbox[0].body)
        r = self.client.post(self.url("/applications/"), {"internship": str(self.internship.pk), "resume": resume_id})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get(self.url(f"/internships/{self.internship.pk}/")).json()["application"]["status"],
                         "applied")

        # company opens -> in review; downloads resume
        self.login(self.company)
        r = self.client.get(self.url(f"/company/applications/{app_id}/"))
        self.assertEqual(r.json()["status"], "in_review")
        self.assertEqual(r.json()["student"]["full_name"], "Asha Kumar")
        r = self.client.get(self.url(f"/resumes/{resume_id}/download/"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), MINIMAL_PDF)
        self.assertEqual(self.client.post(self.url(f"/company/applications/{app_id}/status/"),
                                          {"status": "withdrawn"}).status_code, 400)

        when = timezone.now() + timedelta(days=2)
        r = self.client.post(self.url("/company/interviews/"), {
            "application": app_id, "round_name": "HR round", "scheduled_at": when.isoformat(),
            "duration_minutes": 30, "mode": "video"})
        self.assertEqual(r.status_code, 400)  # meeting link required
        r = self.client.post(self.url("/company/interviews/"), {
            "application": app_id, "round_name": "HR round", "scheduled_at": when.isoformat(),
            "duration_minutes": 30, "mode": "video", "meeting_link": "https://meet.google.com/abc-defg-hij"})
        self.assertEqual(r.status_code, 201, r.content)
        iv_id = r.json()["id"]
        self.assertEqual(Application.objects.get(pk=app_id).status, "interview")

        self.login(self.student)
        r = self.client.get(self.url("/interviews/"))
        self.assertEqual(len(r.json()), 1)
        self.assertNotIn("feedback", r.json()[0])
        r = self.client.post(self.url(f"/interviews/{iv_id}/respond/"), {"response": "reschedule"})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(self.url(f"/interviews/{iv_id}/respond/"), {"response": "accept"})
        self.assertEqual(r.json()["student_response"], "accepted")
        r = self.client.get(self.url(f"/interviews/{iv_id}/calendar.ics"))
        self.assertIn(b"BEGIN:VCALENDAR", r.content)
        self.assertEqual(self.client.get(self.url("/student/dashboard/")).json()["counts"]["interview"], 1)

        self.login(self.company)
        r = self.client.post(self.url(f"/company/interviews/{iv_id}/complete/"), {"feedback": "Strong"})
        self.assertEqual(r.json()["feedback"], "Strong")
        r = self.client.post(self.url(f"/company/applications/{app_id}/status/"), {"status": "selected",
                                                                                   "note": "Welcome!"})
        self.assertEqual(r.json()["status"], "selected")
        self.assertEqual(list(Application.objects.get(pk=app_id).history.values_list("to_status", flat=True)),
                         ["applied", "in_review", "shortlisted", "interview", "selected"])
        self.client.patch(self.url(f"/company/applications/{app_id}/notes/"), {"company_notes": "Great fit"})
        r = self.client.post(self.url(f"/company/applications/{app_id}/message/"), {"subject": "Offer",
                                                                                    "message": "Joining details"})
        self.assertEqual(r.status_code, 200)
        r = self.client.get(self.url("/company/applications/"), {"export": "csv"})
        self.assertIn("Asha Kumar", r.content.decode())
        self.assertEqual(self.client.get(self.url("/company/applications/"), {"status": "selected"}).json()["count"], 1)

        # student sees result + review
        self.login(self.student)
        detail = self.client.get(self.url(f"/applications/{app_id}/")).json()
        self.assertEqual(detail["status"], "selected")
        self.assertEqual(len(detail["history"]), 5)
        slug = self.company.company_profile.slug
        self.assertTrue(self.client.get(self.url(f"/companies/{slug}/")).json()["can_review"])
        r = self.client.post(self.url(f"/companies/{slug}/reviews/"), {"rating": 5, "title": "Great", "body": "Learned a lot"})
        self.assertEqual(r.status_code, 201)
        notes = self.client.get(self.url("/notifications/")).json()
        self.assertGreaterEqual(notes["unread"], 3)
        self.client.post(self.url("/notifications/read_all/"))
        self.assertEqual(self.client.get(self.url("/notifications/")).json()["unread"], 0)

    def test_resume_access_control(self):
        resume_id = self.upload_resume().json()["id"]
        self.login(self.make_company(email="spy@other.in", name="Other"))
        self.assertEqual(self.client.get(self.url(f"/resumes/{resume_id}/download/")).status_code, 403)
        self.login(self.make_student(email="b@example.com"))
        self.assertEqual(self.client.get(self.url(f"/resumes/{resume_id}/download/")).status_code, 403)
        self.logout()
        self.assertEqual(self.client.get(self.url(f"/resumes/{resume_id}/download/")).status_code, 401)

    def test_withdraw_revokes_company_resume_access(self):
        resume = self.add_resume(self.student)
        self.login(self.student)
        app_id = self.client.post(self.url("/applications/"), {"internship": str(self.internship.pk),
                                                                "resume": str(resume.pk)}).json()["id"]
        self.assertEqual(self.client.post(self.url(f"/applications/{app_id}/withdraw/")).json()["status"], "withdrawn")
        self.login(self.company)
        self.assertEqual(self.client.get(self.url(f"/resumes/{resume.pk}/download/")).status_code, 403)

    def test_cannot_apply_to_closed_or_with_others_resume(self):
        resume = self.add_resume(self.student)
        other = self.make_student(email="o@example.com")
        self.login(other)
        r = self.client.post(self.url("/applications/"), {"internship": str(self.internship.pk), "resume": str(resume.pk)})
        self.assertEqual(r.status_code, 400)
        self.internship.status = "closed"
        self.internship.save()
        self.login(self.student)
        r = self.client.post(self.url("/applications/"), {"internship": str(self.internship.pk), "resume": str(resume.pk)})
        self.assertEqual(r.status_code, 400)

    def test_student_profile_and_sections(self):
        self.login(self.student)
        r = self.client.patch(self.url("/student/profile/"), {
            "headline": "Final-year B.Com", "skills": ["Tally", "Excel"], "preferred_categories": [self.cat_fin.pk],
            "preferred_city": self.pune.pk, "preferred_work_modes": ["onsite", "hybrid"], "paid_preference": "paid"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["skills"], ["Excel", "Tally"])
        r = self.client.post(self.url("/student/educations/"), {"level": "ug", "institution": "Mumbai University",
                                                                "degree": "B.Com", "start_year": 2023, "end_year": 2022})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(self.url("/student/educations/"), {"level": "ug", "institution": "Mumbai University",
                                                                "degree": "B.Com", "start_year": 2023, "end_year": 2026})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(self.client.get(self.url("/student/educations/")).json()), 1)
        for path, payload in [("/student/experiences/", {"organisation": "X", "role": "Intern", "start_date": "2025-01-01"}),
                              ("/student/projects/", {"title": "P", "description": "D"}),
                              ("/student/certifications/", {"name": "C", "issuer": "I"})]:
            self.assertEqual(self.client.post(self.url(path), payload).status_code, 201, path)
        self.assertGreater(self.client.get(self.url("/student/profile/")).json()["completion"], 50)

    def test_close_expired_command(self):
        from django.core.management import call_command

        Internship.objects.filter(pk=self.internship.pk).update(deadline=timezone.localdate() - timedelta(days=1))
        call_command("close_expired_internships", verbosity=0)
        self.internship.refresh_from_db()
        self.assertEqual(self.internship.status, "closed")
        self.assertTrue(Interview.objects.count() == 0)


class EducationLevelsTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.make_student())

    def post(self, **body):
        return self.client.post(self.url("/student/educations/"), body, format="json")

    def test_school_needs_only_year_of_passing_and_result(self):
        r = self.post(level="ssc", institution="St. Xavier's High School", end_year=2019, grade="91%")
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual((d["degree"], d["start_year"], d["end_year"], d["grade"], d["is_current"]),
                         ("", None, 2019, "91%", False))
        # a start year sent for 10th/12th is ignored; the year of passing is required
        r = self.post(level="hsc", institution="Navrachana School", degree="Science (PCM)", start_year=2019, end_year=2021)
        self.assertEqual((r.status_code, r.json()["start_year"]), (201, None))
        r = self.post(level="hsc", institution="Navrachana School")
        self.assertEqual(r.status_code, 400)
        self.assertIn("end_year", r.json())

    def test_degree_levels_still_need_degree_and_start_year(self):
        r = self.post(level="ug", institution="MSU Baroda", end_year=2026)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()) & {"degree", "start_year"}, {"degree", "start_year"})
        r = self.post(level="ug", institution="MSU Baroda", degree="B.Com", start_year=2023, end_year=2022)
        self.assertEqual((r.status_code, list(r.json())), (400, ["end_year"]))
        r = self.post(level="ug", institution="MSU Baroda", degree="B.Com", start_year=2023, is_current=True, grade="8.4 CGPA")
        self.assertEqual(r.status_code, 201, r.content)

    def test_order_current_first_then_latest_passing(self):
        self.post(level="ssc", institution="A", end_year=2019)
        self.post(level="hsc", institution="B", end_year=2021)
        self.post(level="ug", institution="C", degree="B.Com", start_year=2021, is_current=True)
        names = [e["institution"] for e in self.client.get(self.url("/student/educations/")).json()]
        self.assertEqual(names, ["C", "B", "A"])
class GenderChoicesTests(BaseTestCase):
    def test_prefer_not_to_say_removed(self):
        genders = [c["value"] for c in self.client.get(self.url("/meta/")).json()["choices"]["gender"]]
        self.assertEqual(genders, ["female", "male", "other"])
        student = self.make_student()
        self.login(student)
        r = self.client.patch(self.url("/student/profile/"), {"gender": "undisclosed"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(self.url("/student/profile/"), {"gender": ""}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
