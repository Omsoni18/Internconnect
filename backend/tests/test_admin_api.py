from core.models import AuditLog, Report
from internships.models import Internship

from .helpers import BaseTestCase


class AdminAPITests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.make_admin()
        self.company = self.make_company()
        self.internship = self.make_internship(self.company)

    def test_all_endpoints_render(self):
        self.login(self.admin)
        for path in ["/admin/stats/", "/admin/users/", "/admin/verifications/?status=all", "/admin/companies/",
                     "/admin/categories/", "/admin/listings/?moderation=all", "/admin/applications/",
                     "/admin/reports/", "/admin/audit-logs/"]:
            self.assertEqual(self.client.get(self.url(path)).status_code, 200, path)

    def test_reports_flag_and_remove(self):
        for i in range(3):
            self.login(self.make_student(email=f"s{i}@example.com"))
            r = self.client.post(self.url(f"/internships/{self.internship.pk}/report/"),
                                 {"reason": "fee", "description": "Asked for a registration fee"})
            self.assertEqual(r.status_code, 201)
        self.internship.refresh_from_db()
        self.assertEqual(self.internship.moderation, "flagged")
        self.login(self.admin)
        listings = self.client.get(self.url("/admin/listings/")).json()
        self.assertEqual(listings["results"][0]["n_reports"], 3)
        self.client.post(self.url(f"/admin/listings/{self.internship.pk}/moderate/"),
                         {"action": "remove", "notes": "Fee confirmed"})
        self.internship.refresh_from_db()
        self.assertEqual(self.internship.moderation, "removed")
        self.assertFalse(Report.objects.filter(status="open").exists())
        self.assertTrue(AuditLog.objects.filter(action="admin.listing_remove").exists())

    def test_company_report_and_resolve(self):
        self.login(self.make_student())
        slug = self.company.company_profile.slug
        self.client.post(self.url(f"/companies/{slug}/report/"), {"reason": "fake", "description": "Not real"})
        self.login(self.admin)
        rep = self.client.get(self.url("/admin/reports/?target=company")).json()["results"][0]
        r = self.client.post(self.url(f"/admin/reports/{rep['id']}/resolve/"), {"action": "resolve", "notes": "Warned"})
        self.assertEqual(r.json()["status"], "resolved")

    def test_suspend_and_deactivate(self):
        self.login(self.admin)
        cid = self.company.company_profile.pk
        self.client.post(self.url(f"/admin/companies/{cid}/suspend/"))
        self.assertFalse(Internship.objects.live().exists())
        self.logout()
        self.assertEqual(self.client.get(self.url(f"/companies/{self.company.company_profile.slug}/")).status_code, 404)
        self.login(self.admin)
        student = self.make_student()
        r = self.client.post(self.url(f"/admin/users/{student.pk}/toggle/"))
        self.assertFalse(r.json()["is_active"])
        self.assertEqual(self.client.post(self.url(f"/admin/users/{self.admin.pk}/toggle/")).status_code, 403)

    def test_categories_crud(self):
        self.login(self.admin)
        r = self.client.post(self.url("/admin/categories/"), {"name": "Aviation", "icon": "airplane", "order": 30})
        self.assertEqual(r.status_code, 201, r.content)
        r = self.client.patch(self.url(f"/admin/categories/{r.json()['id']}/"), {"is_active": False})
        self.assertFalse(r.json()["is_active"])
