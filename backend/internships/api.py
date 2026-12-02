from django.db.models import Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from applications.models import Application
from companies.models import CompanyProfile, CompanyVerification
from core.audit import audit
from core.models import City, Report
from core.permissions import IsCompany, IsStudent, has_role
from notifications.models import Notification
from notifications.services import notify
from students.models import Education, StudentProfile

from . import search as S
from .models import Category, Internship, SavedInternship, Skill
from .serializers import (
    CategorySerializer, CitySerializer, InternshipCardSerializer, InternshipDetailSerializer,
    InternshipWriteSerializer, ManageInternshipSerializer,
)


def _choices(enum):
    return [{"value": v, "label": l} for v, l in enum.choices]


def _pairs(pairs):
    return [{"value": v, "label": l} for v, l in pairs]


@api_view(["GET"])
@permission_classes([AllowAny])
def meta(request):
    """Reference data and option lists for every form and filter in the SPA."""
    from core.places import states as all_states
    states = all_states()
    from accounts.api import _public_cache
    from accounts.models import User
    from interviews.models import Interview

    return _public_cache(Response({
        "categories": CategorySerializer(Category.objects.filter(is_active=True), many=True).data,
        # Only the ~200 major cities ship with the app; every other place is type-to-search
        # (/geo/places/?q=).
        "cities": CitySerializer(City.objects.filter(is_major=True), many=True).data,
        "states": states,
        "choices": {
            "work_mode": _choices(Internship.WorkMode),
            "internship_type": _choices(Internship.Type),
            "kind": _choices(Internship.Kind),
            "salary_min": _pairs(S.SALARY_CHOICES[1:]),
            "qualification": _choices(Internship.Qualification),
            "experience": _choices(Internship.Experience),
            "application_status": _choices(Application.Status),
            "interview_mode": _choices(Interview.Mode),
            "report_reason": _choices(Report.Reason),
            "document_type": _choices(CompanyVerification.DocType),
            "company_size": _choices(CompanyProfile.Size),
            "gender": _choices(StudentProfile.Gender),
            "paid_preference": _choices(StudentProfile.PaidPreference),
            "education_level": _choices(Education.Level),
            "roles": _choices(User.Role),
            "sort": _pairs(S.SORT_CHOICES),
            "duration": _pairs(S.DURATION_CHOICES[1:]),
            "distance": _pairs(S.DISTANCE_CHOICES[1:]),
            "deadline_within": _pairs(S.DEADLINE_CHOICES[1:]),
            "stipend_min": _pairs(S.STIPEND_CHOICES[1:]),
        },
    }), 300)


@api_view(["GET"])
@permission_classes([AllowAny])
def home(request):
    live = Internship.objects.live()
    today = timezone.localdate()
    cats = Category.objects.filter(is_active=True).annotate(live_count=Count(
        "internships", filter=Q(internships__status="published", internships__moderation="approved",
                                internships__deadline__gte=today))).order_by("order", "name")
    top_cities = list(live.exclude(city__isnull=True).values("city__id", "city__name")
                      .annotate(n=Count("id")).order_by("-n")[:8])
    return Response({
        "stats": {
            "internships": live.count(),
            "companies": CompanyProfile.objects.filter(is_verified=True, user__is_active=True).count(),
            "remote": live.filter(work_mode="remote").count(),
            "fields": cats.count(),
        },
        "categories": [dict(CategorySerializer(c).data, live_count=c.live_count) for c in cats],
        "latest": InternshipCardSerializer(
            live.select_related("company", "category", "city", "branch").order_by("-published_at")[:6], many=True).data,
        "top_cities": [{"id": c["city__id"], "name": c["city__name"], "count": c["n"]} for c in top_cities],
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def skill_suggest(request):
    q = request.query_params.get("q", "").strip()
    names = list(Skill.objects.filter(name__icontains=q).values_list("name", flat=True)[:15]) if q else []
    return Response({"results": names})


def _student(request):
    u = request.user
    return u.student_profile if has_role(u, "student") and hasattr(u, "student_profile") else None


class InternshipViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Public search & detail, plus student save/report."""

    permission_classes = [AllowAny]
    serializer_class = InternshipCardSerializer

    def get_queryset(self):
        return Internship.objects.select_related("company", "category", "city", "branch")

    def list(self, request, *args, **kwargs):
        student = _student(request)
        default_near = (student.preferred_city or student.city) if student else None
        form = S.InternshipSearchForm(request.query_params, default_near=default_near)
        if not form.is_valid():
            raise ValidationError(form.errors)
        params = form.cleaned_data
        qs = S.search_internships(params)
        page = self.paginate_queryset(qs)
        data = InternshipCardSerializer(page, many=True).data
        saved = set(map(str, student.saved.values_list("internship_id", flat=True))) if student else set()
        for row in data:
            row["saved"] = row["id"] in saved
        resp = self.get_paginated_response(data)
        near = params.get("near")
        resp.data["near"] = ({"id": near.id, "name": near.name} if hasattr(near, "id")
                             else {"id": None, "name": "your location"} if near else None)
        return resp

    def retrieve(self, request, *args, **kwargs):
        obj = get_object_or_404(self.get_queryset().prefetch_related("skills"), pk=kwargs["pk"])
        user = request.user
        is_owner = has_role(user, "company") and obj.company.user_id == user.pk
        if not obj.is_live and not (is_owner or has_role(user, "admin")):
            raise Http404
        if not is_owner:
            Internship.objects.filter(pk=obj.pk).update(views_count=F("views_count") + 1)
        data = InternshipDetailSerializer(obj).data
        if not is_owner:
            data["views_count"] += 1  # include this view
        company = obj.company
        data["company"].update({"tagline": company.tagline, "description": company.description,
                                "website": company.website, "specialization": company.specialization,
                                "industry": company.industry.name if company.industry else None,
                                "company_size": company.get_company_size_display() if company.company_size else ""})
        # Recruiter details only when the company opted in for this listing.
        data["recruiter"] = ({"name": company.contact_name, "email": company.public_email}
                             if obj.show_recruiter and (company.contact_name or company.public_email) else None)
        student = _student(request)
        app = Application.objects.filter(student=student, internship=obj).first() if student else None
        data.update({
            "is_owner": is_owner,
            "saved": bool(student and SavedInternship.objects.filter(student=student, internship=obj).exists()),
            "application": {"id": str(app.id), "status": app.status, "status_label": app.get_status_display()}
            if app else None,
            "similar": InternshipCardSerializer(
                Internship.objects.live().filter(category=obj.category).exclude(pk=obj.pk)
                .select_related("company", "category", "city", "branch")[:4], many=True).data,
        })
        return Response(data)

    @action(detail=True, methods=["post"], permission_classes=[IsStudent])
    def save(self, request, pk=None):
        obj = get_object_or_404(Internship, pk=pk)
        student = request.user.student_profile
        deleted, _ = SavedInternship.objects.filter(student=student, internship=obj).delete()
        if not deleted:
            if not obj.is_live:
                raise Http404
            SavedInternship.objects.create(student=student, internship=obj)
        return Response({"saved": not deleted})

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated])
    def report(self, request, pk=None):
        obj = get_object_or_404(Internship, pk=pk)
        reason, desc = request.data.get("reason"), (request.data.get("description") or "").strip()
        if reason not in Report.Reason.values or not desc:
            raise ValidationError({"detail": "Choose a reason and describe the problem."})
        r = Report.objects.create(reporter=request.user, target_type="internship", internship=obj, reason=reason,
                                  description=desc[:2000])
        if obj.reports.filter(status="open").count() >= 3 and obj.moderation == Internship.Moderation.APPROVED:
            obj.moderation = Internship.Moderation.FLAGGED
            obj.moderation_note = "Automatically flagged after multiple user reports."
            obj.save(update_fields=["moderation", "moderation_note", "updated_at"])
            audit(None, "internship.auto_flagged", obj)
        audit(request, "report.created", r, reason=reason)
        return Response({"detail": "Thanks - our trust & safety team will review this listing."}, status=201)


class ManageInternshipViewSet(viewsets.ModelViewSet):
    """Company-side listing management: /company/internships/."""

    permission_classes = [IsCompany]
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        qs = (Internship.objects.filter(company=self.request.user.company_profile)
              .select_related("company", "category", "city", "branch").prefetch_related("skills")
              .annotate(n_apps=Count("applications", distinct=True),
                        n_new=Count("applications", filter=Q(applications__status="applied"), distinct=True))
              .order_by("-created_at"))
        st = self.request.query_params.get("status")
        if st in Internship.Status.values:
            qs = qs.filter(status=st)
        kind = self.request.query_params.get("kind")
        if kind in Internship.Kind.values:
            qs = qs.filter(kind=kind)
        return qs

    def get_serializer_class(self):
        return InternshipWriteSerializer if self.action in ("create", "partial_update") else ManageInternshipSerializer

    def _out(self, obj, status=200):
        return Response(ManageInternshipSerializer(self.get_queryset().get(pk=obj.pk)).data, status=status)

    def create(self, request, *args, **kwargs):
        company = request.user.company_profile
        ser = InternshipWriteSerializer(data=request.data, context={"company": company})
        ser.is_valid(raise_exception=True)
        publish = bool(request.data.get("publish")) and company.can_publish
        obj = ser.save(company=company, status=Internship.Status.PUBLISHED if publish else Internship.Status.DRAFT)
        audit(request, "internship.created", obj, status=obj.status)
        return self._out(obj, 201)

    def partial_update(self, request, *args, **kwargs):
        obj = self.get_object()
        if obj.moderation == Internship.Moderation.REMOVED:
            raise PermissionDenied("This listing was removed by an admin and can't be edited.")
        ser = InternshipWriteSerializer(obj, data=request.data, partial=True, context={"company": obj.company})
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        audit(request, "internship.updated", obj)
        return self._out(obj)

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        if obj.applications.exists():
            raise ValidationError({"detail": "Listings with applications can't be deleted - close it instead."})
        audit(request, "internship.deleted", obj)
        obj.delete()
        return Response(status=204)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        obj = self.get_object()
        company = request.user.company_profile
        if not company.can_publish:
            raise PermissionDenied("Your company must be verified before listings can go live.")
        if obj.moderation == Internship.Moderation.REMOVED:
            raise PermissionDenied("This listing was removed by an admin.")
        if obj.is_expired:
            raise ValidationError({"detail": "Update the deadline before publishing this listing."})
        obj.status, obj.closed_at = Internship.Status.PUBLISHED, None
        obj.save()
        audit(request, "internship.publish", obj)
        return self._out(obj)

    @action(detail=True, methods=["post"])
    def unpublish(self, request, pk=None):
        obj = self.get_object()
        obj.status = Internship.Status.DRAFT
        obj.save(update_fields=["status", "updated_at"])
        audit(request, "internship.unpublish", obj)
        return self._out(obj)

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        """Temporarily stop new applications (hidden from search) without closing the listing."""
        obj = self.get_object()
        if obj.status != Internship.Status.PUBLISHED:
            raise ValidationError({"detail": "Only live listings can be paused."})
        obj.status = Internship.Status.PAUSED
        obj.save(update_fields=["status", "updated_at"])
        audit(request, "internship.pause", obj)
        return self._out(obj)

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        obj = self.get_object()
        if obj.status != Internship.Status.PAUSED:
            raise ValidationError({"detail": "This listing isn't paused."})
        return self.publish(request, pk)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        obj = self.get_object()
        obj.status, obj.closed_at = Internship.Status.CLOSED, timezone.now()
        obj.save(update_fields=["status", "closed_at", "updated_at"])
        for app in obj.applications.filter(status__in=["applied", "in_review"]).select_related("student__user"):
            notify(app.student.user, f"{obj.title} is now closed",
                   f"{obj.company.name} has closed applications for this {obj.get_kind_display().lower()}.",
                   link=f"/applications/{app.pk}", kind=Notification.Kind.LISTING)
        audit(request, "internship.close", obj)
        return self._out(obj)

