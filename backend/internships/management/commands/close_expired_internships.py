"""Close published internships whose application deadline has passed.

Schedule daily, e.g. cron:  10 0 * * *  python manage.py close_expired_internships
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.audit import audit
from internships.models import Internship
from notifications.models import Notification
from notifications.services import notify


class Command(BaseCommand):
    help = "Close internships whose deadline has passed and notify the company."

    def handle(self, *args, **opts):
        today = timezone.localdate()
        expired = Internship.objects.filter(status=Internship.Status.PUBLISHED, deadline__lt=today).select_related(
            "company__user"
        )
        count = 0
        for obj in expired:
            obj.status = Internship.Status.CLOSED
            obj.closed_at = timezone.now()
            obj.save(update_fields=["status", "closed_at", "updated_at"])
            audit(None, "internship.auto_closed", obj)
            notify(
                obj.company.user,
                f"'{obj.title}' closed automatically",
                "The application deadline passed. Review your applicants or re-open it with a new deadline.",
                link="/company/internships",
                kind=Notification.Kind.LISTING,
            )
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Closed {count} expired internship(s)."))
