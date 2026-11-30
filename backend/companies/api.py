from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from applications.models import Application
from applications.serializers import CompanyApplicationSerializer
from core.audit import audit
from core.media import media_url
from core.models import City, Report
from core.permissions import IsCompany, has_role
from core.validators import validate_image
from internships.models import Category, Internship
from internships.serializers import InternshipCardSerializer
from interviews.models import Interview
from interviews.serializers import InterviewSerializer
from notifications.models import Notification
from notifications.services import notify_many

from .models import CompanyProfile, CompanyVerification, Review

FREE_MAIL_DOMAINS = {"gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "rediffmail.com",
                     "live.com", "icloud.com", "proton.me", "protonmail.com"}


class CompanyProfileSerializer(serializers.ModelSerializer):
    logo = serializers.SerializerMethodField()
    industry = serializers.PrimaryKeyRelatedField(queryset=Category.objects.filter(is_active=True), allow_null=True,
                                                  required=False)
    city = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), allow_null=True, required=False)
    industry_name = serializers.CharField(source="industry.name", read_only=True, default=None)
    city_name = serializers.SerializerMethodField()
    size_label = serializers.CharField(source="get_company_size_display", read_only=True)

    class Meta:
        model = CompanyProfile
        fields = ["id", "name", "slug", "logo", "tagline", "description", "industry", "industry_name", "website",
                  "company_size", "size_label", "founded_year", "city", "city_name", "address", "contact_name",
                  "contact_phone", "linkedin_url", "is_verified", "is_suspended"]
        read_only_fields = ["slug", "is_verified", "is_suspended"]

    def get_logo(self, obj):
        return media_url(obj.logo)

    def get_city_name(self, obj):
        return str(obj.city) if obj.city else None

    def validate_name(self, value):
        if self.instance and self.instance.is_verified and value != self.instance.name:
            raise serializers.ValidationError("Contact support to rename a verified company.")
        return value


class VerificationSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    document_type_label = serializers.CharField(source="get_document_type_display", read_only=True)

    class Meta:
        model = CompanyVerification
        fields = ["id", "legal_name", "gstin", "cin", "document_type", "document_type_label", "official_email",
                  "document", "status", "status_label", "reviewer_notes", "created_at", "reviewed_at"]
        read_only_fields = ["status", "reviewer_notes", "reviewed_at"]
        extra_kwargs = {"document": {"write_only": True}}

    def to_internal_value(self, data):
        # Normalise identifiers before the GSTIN/CIN format validators run.
        data = data.copy()
        for key in ("gstin", "cin"):
            if isinstance(data.get(key), str):
                data[key] = data[key].strip().upper()
        return super().to_internal_value(data)

    def validate_official_email(self, v):
        v = v.lower()
        if v.split("@")[-1] in FREE_MAIL_DOMAINS:
            raise serializers.ValidationError("Use an email address on your company's own domain.")
        return v

    def validate(self, attrs):
        if attrs.get("document_type") in ("gst", "coi") and not attrs.get("gstin") and not attrs.get("cin"):
            raise serializers.ValidationError({"gstin": "Enter your GSTIN or CIN for this document type."})
        return attrs


class ReviewSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="student.user.get_short_name", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "rating", "title", "body", "author", "created_at"]


def _company(request):
    return request.user.company_profile


@api_view(["GET", "PATCH"])
@permission_classes([IsCompany])
def profile(request):
    cp = _company(request)
    if request.method == "PATCH":
        ser = CompanyProfileSerializer(cp, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        for obj in cp.internships.all():
            obj.refresh_search_vector()
    return Response(CompanyProfileSerializer(cp).data)


@api_view(["POST", "DELETE"])
@permission_classes([IsCompany])
@parser_classes([MultiPartParser, FormParser])
def logo(request):
    cp = _company(request)
    if request.method == "DELETE":
        cp.logo.delete(save=True)
    else:
        upload = request.FILES.get("logo")
        if not upload:
            raise ValidationError({"logo": "Choose an image."})
        try:
            validate_image(upload)
        except DjangoValidationError as exc:
            raise ValidationError({"logo": exc.messages})
        if cp.logo:
            cp.logo.delete(save=False)
        cp.logo = upload
        cp.save(update_fields=["logo", "updated_at"])
    return Response(CompanyProfileSerializer(cp).data)


@api_view(["GET", "POST"])
@permission_classes([IsCompany])
@parser_classes([MultiPartParser, FormParser])
def verifications(request):
    cp = _company(request)
    history = cp.verifications.all()
    pending = history.filter(status="pending").exists()
    if request.method == "POST":
        if cp.is_verified:
            raise ValidationError({"detail": "Your company is already verified."})
        if pending:
            raise ValidationError({"detail": "A verification request is already under review."})
        ser = VerificationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ser.save(company=cp)
        audit(request, "company.verification_submitted", cp)
        admins = get_user_model().objects.filter(Q(is_staff=True) | Q(role="admin"), is_active=True)
        notify_many(admins, "New company verification request", f"{cp.name} submitted documents.",
                    link="/staff/verifications", kind=Notification.Kind.VERIFICATION, email=False)
        history = cp.verifications.all()
        pending = True
    return Response({"is_verified": cp.is_verified, "pending": pending,
                     "history": VerificationSerializer(history, many=True).data},
                    status=201 if request.method == "POST" else 200)


@api_view(["GET"])
@permission_classes([IsCompany])
def dashboard(request):
    cp = _company(request)
    listings = cp.internships.all()
    apps = Application.objects.filter(internship__company=cp).exclude(status="withdrawn")
    upcoming = Interview.objects.filter(
        application__internship__company=cp, status__in=["scheduled", "reschedule"], scheduled_at__gte=timezone.now()
    ).select_related("application__student__user", "application__internship__company").order_by("scheduled_at")[:5]
    top = listings.filter(status="published").annotate(n_apps=Count("applications")).select_related(
        "company", "category", "city").order_by("-published_at")[:5]
    latest_v = cp.latest_verification
    return Response({
        "company": CompanyProfileSerializer(cp).data,
        "verification_status": latest_v.status if latest_v else None,
        "stats": {
            "live": listings.filter(status="published", deadline__gte=timezone.localdate()).count(),
            "drafts": listings.filter(status="draft").count(),
            "applications": apps.count(),
            "new": apps.filter(status="applied").count(),
            "shortlisted": apps.filter(status="shortlisted").count(),
            "selected": apps.filter(status="selected").count(),
        },
        "recent_applications": CompanyApplicationSerializer(
            apps.select_related("student__user", "student__city", "internship__company", "internship__category",
                                "internship__city", "resume").order_by("-created_at")[:6], many=True).data,
        "top_listings": [dict(InternshipCardSerializer(i).data, n_apps=i.n_apps, views_count=i.views_count)
                         for i in top],
        "upcoming_interviews": InterviewSerializer(upcoming, many=True, context={"company": True}).data,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def public_profile(request, slug):
    cp = get_object_or_404(CompanyProfile.objects.select_related("city", "industry", "user"), slug=slug)
    if not cp.user.is_active or cp.is_suspended:
        raise Http404
    can_review = False
    user = request.user
    if has_role(user, "student"):
        sp = user.student_profile
        can_review = (Application.objects.filter(student=sp, internship__company=cp).exists()
                      and not Review.objects.filter(student=sp, company=cp).exists())
    data = CompanyProfileSerializer(cp).data
    for private in ("contact_name", "contact_phone", "address"):
        data.pop(private)
    data.update({
        "average_rating": cp.average_rating,
        "listings": InternshipCardSerializer(
            Internship.objects.live().filter(company=cp).select_related("company", "category", "city"), many=True).data,
        "reviews": ReviewSerializer(cp.reviews.filter(is_visible=True).select_related("student__user"), many=True).data,
        "can_review": can_review,
        "is_owner": bool(user.is_authenticated and cp.user_id == user.pk),
    })
    return Response(data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def submit_review(request, slug):
    cp = get_object_or_404(CompanyProfile, slug=slug)
    if not has_role(request.user, "student"):
        raise ValidationError({"detail": "Only students can review companies."})
    sp = request.user.student_profile
    if not Application.objects.filter(student=sp, internship__company=cp).exists():
        raise ValidationError({"detail": "You can review a company after applying to one of its internships."})
    if Review.objects.filter(student=sp, company=cp).exists():
        raise ValidationError({"detail": "You've already reviewed this company."})
    ser = ReviewSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    ser.save(student=sp, company=cp)
    return Response(ser.data, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def report_company(request, slug):
    cp = get_object_or_404(CompanyProfile, slug=slug)
    reason, desc = request.data.get("reason"), (request.data.get("description") or "").strip()
    if reason not in Report.Reason.values or not desc:
        raise ValidationError({"detail": "Choose a reason and describe the problem."})
    r = Report.objects.create(reporter=request.user, target_type="company", company=cp, reason=reason,
                              description=desc[:2000])
    audit(request, "report.created", r, reason=reason)
    return Response({"detail": "Thanks - our trust & safety team will review this company."}, status=201)
