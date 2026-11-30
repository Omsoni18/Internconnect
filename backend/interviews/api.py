from datetime import timedelta
from datetime import timezone as dt_timezone

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from applications import services as app_services
from applications.models import Application
from core.audit import audit
from core.permissions import IsCompany, IsStudent
from notifications.models import Notification
from notifications.services import notify

from .models import Interview
from .serializers import InterviewSerializer, InterviewWriteSerializer, RespondSerializer


def _fmt(dt):
    return timezone.localtime(dt).strftime("%a %d %b %Y, %I:%M %p IST")


def _scope(qs, request):
    now = timezone.now()
    if request.query_params.get("scope") == "past":
        return qs.filter(_past_q(now)).order_by("-scheduled_at")
    return qs.filter(scheduled_at__gte=now - timedelta(hours=2)).exclude(
        status=Interview.Status.CANCELLED).order_by("scheduled_at")


def _past_q(now):
    return Q(scheduled_at__lt=now - timedelta(hours=2)) | Q(status=Interview.Status.CANCELLED)


class StudentInterviewViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """/interviews/ - the student's interviews. ?scope=upcoming|past"""

    permission_classes = [IsStudent]
    serializer_class = InterviewSerializer
    pagination_class = None

    def get_queryset(self):
        qs = Interview.objects.filter(application__student=self.request.user.student_profile).select_related(
            "application__internship__company", "application__student__user")
        return _scope(qs, self.request) if self.action == "list" else qs

    @action(detail=True, methods=["post"])
    def respond(self, request, pk=None):
        iv = self.get_object()
        if not iv.is_upcoming:
            raise ValidationError({"detail": "This interview can no longer be changed."})
        ser = RespondSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        choice, note = ser.validated_data["response"], ser.validated_data.get("note", "")
        iv.student_note = note
        if choice == "accept":
            iv.student_response, iv.status, msg = Interview.Response.ACCEPTED, Interview.Status.SCHEDULED, "confirmed"
        elif choice == "decline":
            iv.student_response, iv.status, msg = Interview.Response.DECLINED, Interview.Status.CANCELLED, "declined"
        else:
            iv.student_response, iv.status = Interview.Response.PENDING, Interview.Status.RESCHEDULE_REQUESTED
            msg = "asked to reschedule"
        iv.save()
        app = iv.application
        audit(request, f"interview.student_{choice}", iv)
        notify(app.internship.company.user, f"{request.user.get_full_name()} {msg} the interview",
               f"{app.internship.title} - {iv.round_name} on {_fmt(iv.scheduled_at)}." + (f"\nNote: {note}" if note else ""),
               link=f"/company/applications/{app.pk}", kind=Notification.Kind.INTERVIEW, sender=request.user)
        return Response(InterviewSerializer(iv).data)


class CompanyInterviewViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                              viewsets.GenericViewSet):
    """/company/interviews/ - schedule (POST with `application`), reschedule (PATCH), cancel, complete."""

    permission_classes = [IsCompany]
    serializer_class = InterviewSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        qs = Interview.objects.filter(
            application__internship__company=self.request.user.company_profile
        ).select_related("application__internship__company", "application__student__user")
        return _scope(qs, self.request) if self.action == "list" else qs

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "company": True}

    def create(self, request, *args, **kwargs):
        app = get_object_or_404(
            Application.objects.select_related("student__user", "internship__company"),
            pk=request.data.get("application"), internship__company=request.user.company_profile,
        )
        if not app.is_active:
            raise ValidationError({"detail": "Interviews can only be scheduled for active applications."})
        ser = InterviewWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        with transaction.atomic():
            if app.status in (Application.Status.APPLIED, Application.Status.IN_REVIEW):
                app = app_services.change_status(request, app, Application.Status.SHORTLISTED)
            if app.status == Application.Status.SHORTLISTED:
                app = app_services.change_status(request, app, Application.Status.INTERVIEW)
            iv = ser.save(application=app, created_by=request.user)
        audit(request, "interview.scheduled", iv)
        notify(app.student.user, f"Interview invitation: {app.internship.title}",
               f"{app.internship.company.name} invited you to '{iv.round_name}' on {_fmt(iv.scheduled_at)} "
               f"({iv.get_mode_display()}). Please confirm.",
               link="/interviews", kind=Notification.Kind.INTERVIEW, sender=request.user)
        return Response(self.get_serializer(iv).data, status=201)

    def partial_update(self, request, pk=None):
        iv = self.get_object()
        if iv.status in (Interview.Status.CANCELLED, Interview.Status.COMPLETED):
            raise ValidationError({"detail": "This interview can no longer be changed."})
        ser = InterviewWriteSerializer(iv, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        iv = ser.save(status=Interview.Status.SCHEDULED, student_response=Interview.Response.PENDING)
        audit(request, "interview.rescheduled", iv)
        notify(iv.application.student.user, f"Interview updated: {iv.application.internship.title}",
               f"New time: {_fmt(iv.scheduled_at)} ({iv.get_mode_display()}). Please confirm.",
               link="/interviews", kind=Notification.Kind.INTERVIEW, sender=request.user)
        return Response(self.get_serializer(iv).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        iv = self.get_object()
        if iv.status not in (Interview.Status.SCHEDULED, Interview.Status.RESCHEDULE_REQUESTED):
            raise ValidationError({"detail": "Only scheduled interviews can be cancelled."})
        iv.status = Interview.Status.CANCELLED
        iv.save(update_fields=["status", "updated_at"])
        notify(iv.application.student.user, f"Interview cancelled: {iv.application.internship.title}",
               f"The interview on {_fmt(iv.scheduled_at)} was cancelled by the company.",
               link="/interviews", kind=Notification.Kind.INTERVIEW, sender=request.user)
        audit(request, "interview.cancel", iv)
        return Response(self.get_serializer(iv).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        iv = self.get_object()
        if iv.status == Interview.Status.CANCELLED:
            raise ValidationError({"detail": "Cancelled interviews can't be completed."})
        iv.status = Interview.Status.COMPLETED
        iv.feedback = str(request.data.get("feedback", ""))[:5000]
        iv.save(update_fields=["status", "feedback", "updated_at"])
        audit(request, "interview.complete", iv)
        return Response(self.get_serializer(iv).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ics(request, pk):
    """iCalendar file for the student or company of the interview."""
    iv = get_object_or_404(Interview.objects.select_related("application__internship__company",
                                                            "application__student"), pk=pk)
    u, app = request.user, iv.application
    if not ((u.is_student and app.student.user_id == u.pk) or (u.is_company and app.internship.company.user_id == u.pk)):
        raise PermissionDenied

    def esc(text):
        return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    fmt = "%Y%m%dT%H%M%SZ"
    start, end = iv.scheduled_at.astimezone(dt_timezone.utc), iv.ends_at.astimezone(dt_timezone.utc)
    where = iv.meeting_link or iv.location or iv.get_mode_display()
    body = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//InternConnect//Interviews//EN", "BEGIN:VEVENT",
        f"UID:{iv.pk}@internconnect", f"DTSTAMP:{timezone.now().astimezone(dt_timezone.utc).strftime(fmt)}",
        f"DTSTART:{start.strftime(fmt)}", f"DTEND:{end.strftime(fmt)}",
        f"SUMMARY:{esc(f'{iv.round_name} - {app.internship.title} ({app.internship.company.name})')}",
        f"LOCATION:{esc(where)}", f"DESCRIPTION:{esc(iv.instructions)}", "END:VEVENT", "END:VCALENDAR", "",
    ])
    resp = HttpResponse(body, content_type="text/calendar")
    resp["Content-Disposition"] = f'attachment; filename="interview-{str(iv.pk)[:8]}.ics"'
    return resp
