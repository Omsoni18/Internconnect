from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.audit import audit
from notifications.models import Notification
from notifications.services import notify

from .models import Application, ApplicationStatusHistory

STATUS_MESSAGES = {
    Application.Status.IN_REVIEW: "Your application is being reviewed.",
    Application.Status.SHORTLISTED: "Good news - you've been shortlisted!",
    Application.Status.INTERVIEW: "You've been invited to an interview.",
    Application.Status.SELECTED: "Congratulations - you've been selected!",
    Application.Status.REJECTED: "The company has decided not to move forward with your application.",
}


@transaction.atomic
def apply(request, student, internship, resume, cover_letter="", availability="", branch=None, answers=None):
    if not internship.is_live:
        raise ValidationError(f"This {internship.get_kind_display().lower()} is no longer accepting applications.")
    if resume.student_id != student.pk:
        raise ValidationError("Invalid resume.")
    try:
        with transaction.atomic():
            app = Application.objects.create(
                student=student, internship=internship, resume=resume,
                cover_letter=cover_letter, availability=availability, branch=branch, answers=answers or [],
            )
    except IntegrityError:
        raise ValidationError(f"You have already applied to this {internship.get_kind_display().lower()}.")
    ApplicationStatusHistory.objects.create(application=app, to_status=app.status, changed_by=request.user)
    audit(request, "application.created", app)
    notify(
        internship.company.user,
        f"New applicant for {internship.title}",
        f"{student.user.get_full_name()} applied.",
        link=f"/company/applications/{app.pk}",
        kind=Notification.Kind.APPLICATION,
        sender=request.user,
    )
    return app


@transaction.atomic
def change_status(request, application, new_status, note=""):
    """Company-driven status change with transition rules, history and notification."""
    app = Application.objects.select_for_update().get(pk=application.pk)
    if app.status == new_status:
        return app
    if not app.can_transition(new_status):
        raise ValidationError(
            f"Can't move an application from '{app.get_status_display()}' to "
            f"'{Application.Status(new_status).label}'."
        )
    old = app.status
    app.status = new_status
    app.status_changed_at = timezone.now()
    app.save(update_fields=["status", "status_changed_at", "updated_at"])
    ApplicationStatusHistory.objects.create(
        application=app, from_status=old, to_status=new_status, changed_by=request.user, note=note[:500]
    )
    audit(request, "application.status_changed", app, from_status=old, to_status=new_status)
    if new_status in STATUS_MESSAGES and new_status != Application.Status.INTERVIEW:
        msg = STATUS_MESSAGES[new_status] + (f"\n\nMessage from the company: {note}" if note else "")
        notify(app.student.user, f"{app.internship.title}: {app.get_status_display()}", msg,
               link=f"/applications/{app.pk}", kind=Notification.Kind.APPLICATION, sender=request.user)
    return app


@transaction.atomic
def withdraw(request, application):
    app = Application.objects.select_for_update().get(pk=application.pk)
    if not app.is_active:
        raise ValidationError("Only active applications can be withdrawn.")
    old = app.status
    app.status = Application.Status.WITHDRAWN
    app.status_changed_at = timezone.now()
    app.save(update_fields=["status", "status_changed_at", "updated_at"])
    ApplicationStatusHistory.objects.create(application=app, from_status=old, to_status=app.status,
                                            changed_by=request.user)
    app.interviews.filter(status__in=["scheduled", "reschedule"]).update(status="cancelled")
    audit(request, "application.withdrawn", app)
    notify(app.internship.company.user, f"Application withdrawn - {app.internship.title}",
           f"{app.student.user.get_full_name()} withdrew their application.",
           link=f"/company/applications/{app.pk}", kind=Notification.Kind.APPLICATION, email=False)
    return app
