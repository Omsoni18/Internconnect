import csv
import uuid

from django.db.models import Q
from django.http import HttpResponse
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from core.audit import audit
from core.permissions import IsCompany, IsStudent
from internships.models import Internship
from interviews.serializers import InterviewSerializer
from notifications.models import Notification
from notifications.services import notify
from students.models import Resume
from students.serializers import StudentPublicSerializer

from . import services
from .models import Application
from .serializers import (
    ApplySerializer, CompanyApplicationSerializer, HistorySerializer, MessageSerializer, StatusChangeSerializer,
    StudentApplicationSerializer,
)


class StudentApplicationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """/applications/ - the signed-in student's applications."""

    permission_classes = [IsStudent]
    serializer_class = StudentApplicationSerializer

    def get_queryset(self):
        qs = Application.objects.filter(student=self.request.user.student_profile).select_related(
            "internship__company", "internship__city", "internship__category", "resume", "branch")
        kind = self.request.query_params.get("kind")
        if kind in ("internship", "job"):
            qs = qs.filter(internship__kind=kind)
        st = self.request.query_params.get("status")
        if st == "active":
            qs = qs.filter(status__in=Application.ACTIVE_STATUSES)
        elif st in Application.Status.values:
            qs = qs.filter(status=st)
        return qs

    def retrieve(self, request, *args, **kwargs):
        app = self.get_object()
        data = self.get_serializer(app).data
        data["history"] = HistorySerializer(app.history.select_related("changed_by"), many=True).data
        data["interviews"] = InterviewSerializer(app.interviews.all(), many=True).data
        data["pipeline"] = [{"value": s, "label": Application.Status(s).label} for s in Application.PIPELINE]
        return Response(data)

    def create(self, request):
        """Apply to a live internship."""
        ser = ApplySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        student = request.user.student_profile
        internship = Internship.objects.live().filter(pk=ser.validated_data["internship"]).select_related(
            "company__user").first()
        if internship is None:
            raise ValidationError({"detail": "This internship is no longer accepting applications."})
        resume = Resume.objects.filter(pk=ser.validated_data["resume"], student=student).first()
        if resume is None:
            raise ValidationError({"resume": "Choose one of your resumes."})
        # Multi-office roles: the student picks the office. Single-office roles default to it.
        offices = internship.office_choices()
        branch = None
        if len(offices) > 1:
            branch = next((b for b in offices if str(b.pk) == str(ser.validated_data.get("branch") or "")), None)
            if branch is None:
                raise ValidationError({"branch": "Choose the office you'd like to work at."})
        elif offices:
            branch = offices[0]
        # Screening questions: one non-empty answer per question, in order.
        answers = [a.strip() for a in ser.validated_data.get("answers", [])]
        if len(answers) != len(internship.questions) or any(not a for a in answers):
            raise ValidationError({"answers": "Please answer every question from the company."})
        app = services.apply(request, student, internship, resume, ser.validated_data.get("cover_letter", ""),
                             ser.validated_data.get("availability", ""), branch=branch,
                             answers=[{"question": q, "answer": a} for q, a in zip(internship.questions, answers)])
        return Response(self.get_serializer(app).data, status=201)

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        app = services.withdraw(request, self.get_object())
        return Response(self.get_serializer(app).data)


def _uuid_or_none(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


class CompanyApplicationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """/company/applications/ - applicants to the signed-in company's listings."""

    permission_classes = [IsCompany]
    serializer_class = CompanyApplicationSerializer

    def get_queryset(self):
        qs = (Application.objects.filter(internship__company=self.request.user.company_profile)
              .exclude(status=Application.Status.WITHDRAWN)
              .select_related("student__user", "student__city", "internship__company", "internship__category",
                              "internship__city", "internship__branch", "resume").order_by("-created_at"))
        if self.action != "list":
            return qs
        p = self.request.query_params
        if p.get("internship"):
            iid = _uuid_or_none(p["internship"])
            qs = qs.filter(internship_id=iid) if iid else qs.none()
        if p.get("status") in Application.Status.values:
            qs = qs.filter(status=p["status"])
        if p.get("kind") in ("internship", "job"):
            qs = qs.filter(internship__kind=p["kind"])
        if q := (p.get("q") or "").strip():
            qs = qs.filter(Q(student__user__full_name__icontains=q) | Q(student__user__email__icontains=q)
                           | Q(student__skills__name__icontains=q)).distinct()
        return qs

    def list(self, request, *args, **kwargs):
        if request.query_params.get("export") == "csv":
            qs = self.get_queryset()
            audit(request, "applications.exported", request.user.company_profile, count=qs.count())
            return self._csv(qs)
        return super().list(request, *args, **kwargs)

    @staticmethod
    def _csv(qs):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="applicants.csv"'
        w = csv.writer(response)
        w.writerow(["Name", "Email", "Phone", "Internship", "Status", "Applied on", "City", "Availability"])
        for a in qs:
            u = a.student.user
            row = [u.get_full_name(), u.email or "", u.phone or "", a.internship.title, a.get_status_display(),
                   a.created_at.strftime("%Y-%m-%d"), str(a.student.city or ""), a.availability]
            w.writerow(["'" + c if c and c[0] in "=+-@" else c for c in row])  # spreadsheet formula injection
        return response

    def retrieve(self, request, *args, **kwargs):
        app = self.get_object()
        if app.status == Application.Status.APPLIED:
            app = services.change_status(request, app, Application.Status.IN_REVIEW)
            app = self.get_queryset().get(pk=app.pk)
        data = self.get_serializer(app).data
        data.update({
            "cover_letter": app.cover_letter,
            "availability": app.availability,
            "company_notes": app.company_notes,
            "is_active": app.is_active,
            "student": StudentPublicSerializer(app.student).data,
            "history": HistorySerializer(app.history.select_related("changed_by"), many=True).data,
            "interviews": InterviewSerializer(app.interviews.all(), many=True, context={"company": True}).data,
            "other_applications": [
                {"id": str(o.pk), "title": o.internship.title}
                for o in app.student.applications.filter(internship__company=app.internship.company)
                .exclude(pk=app.pk).select_related("internship")],
        })
        return Response(data)

    @action(detail=True, methods=["post"])
    def status(self, request, pk=None):
        app = self.get_object()
        ser = StatusChangeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if ser.validated_data["status"] == Application.Status.INTERVIEW:
            raise ValidationError({"status": "Schedule an interview to move a candidate to the interview stage."})
        app = services.change_status(request, app, ser.validated_data["status"], ser.validated_data.get("note", ""))
        return Response(self.get_serializer(app).data)

    @action(detail=True, methods=["patch"])
    def notes(self, request, pk=None):
        app = self.get_object()
        app.company_notes = str(request.data.get("company_notes", ""))[:5000]
        app.save(update_fields=["company_notes", "updated_at"])
        return Response({"company_notes": app.company_notes})

    @action(detail=True, methods=["post"])
    def message(self, request, pk=None):
        app = self.get_object()
        ser = MessageSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        notify(app.student.user, f"{app.internship.company.name}: {ser.validated_data['subject']}",
               ser.validated_data["message"], link=f"/applications/{app.pk}", kind=Notification.Kind.MESSAGE,
               sender=request.user)
        audit(request, "application.message_sent", app)
        return Response({"detail": "Message sent to the candidate."})

