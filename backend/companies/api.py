from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Avg, Count, Q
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
from core.validators import clean_photo, validate_image
from internships.models import Category, Internship
from internships.serializers import InternshipCardSerializer
from interviews.models import Interview
from interviews.serializers import InterviewSerializer
from notifications.models import Notification
from notifications.services import notify_many

from .models import CompanyBranch, CompanyPhoto, CompanyPlace, CompanyProfile, CompanyVerification, PlaceClaim, Review

# (min_lat, min_lng, max_lat, max_lng) - generous box around India incl. islands.
INDIA_BOUNDS = (6.0, 68.0, 37.6, 97.5)

FREE_MAIL_DOMAINS = {"gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "rediffmail.com",
                     "live.com", "icloud.com", "proton.me", "protonmail.com"}


class CompanyProfileSerializer(serializers.ModelSerializer):
    logo = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()
    industry = serializers.PrimaryKeyRelatedField(queryset=Category.objects.filter(is_active=True), allow_null=True,
                                                  required=False)
    city = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), allow_null=True, required=False)
    industry_name = serializers.CharField(source="industry.name", read_only=True, default=None)
    city_name = serializers.SerializerMethodField()
    size_label = serializers.CharField(source="get_company_size_display", read_only=True)

    class Meta:
        model = CompanyProfile
        fields = ["id", "name", "slug", "logo", "cover_image", "tagline", "description", "industry", "industry_name", "website",
                  "company_size", "size_label", "founded_year", "city", "city_name", "address", "contact_name",
                  "contact_phone", "linkedin_url", "latitude", "longitude", "address_public", "is_verified",
                  "is_suspended"]
        read_only_fields = ["slug", "is_verified", "is_suspended"]

    def get_logo(self, obj):
        return media_url(obj.logo)

    def get_cover_image(self, obj):
        return media_url(obj.cover_image)

    def get_city_name(self, obj):
        return str(obj.city) if obj.city else None

    def validate(self, attrs):
        lat = attrs.get("latitude", getattr(self.instance, "latitude", None))
        lng = attrs.get("longitude", getattr(self.instance, "longitude", None))
        if (lat is None) != (lng is None):
            raise serializers.ValidationError({"latitude": "Set both latitude and longitude, or clear both."})
        if lat is not None and not (INDIA_BOUNDS[0] <= float(lat) <= INDIA_BOUNDS[2]
                                    and INDIA_BOUNDS[1] <= float(lng) <= INDIA_BOUNDS[3]):
            raise serializers.ValidationError({"latitude": "The office pin must be inside India."})
        return attrs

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
        "company", "category", "city", "branch").order_by("-published_at")[:5]
    latest_v = cp.latest_verification
    return Response({
        "company": CompanyProfileSerializer(cp).data,
        "verification_status": latest_v.status if latest_v else None,
        "stats": {
            "live": listings.filter(status="published", deadline__gte=timezone.localdate()).count(),
            "live_internships": listings.filter(kind="internship", status="published",
                                                deadline__gte=timezone.localdate()).count(),
            "live_jobs": listings.filter(kind="job", status="published", deadline__gte=timezone.localdate()).count(),
            "job_applications": apps.filter(internship__kind="job").count(),
            "internship_applications": apps.filter(internship__kind="internship").count(),
            "drafts": listings.filter(status="draft").count(),
            "applications": apps.count(),
            "new": apps.filter(status="applied").count(),
            "shortlisted": apps.filter(status="shortlisted").count(),
            "selected": apps.filter(status="selected").count(),
        },
        "recent_applications": CompanyApplicationSerializer(
            apps.select_related("student__user", "student__city", "internship__company", "internship__category",
                                "internship__city", "internship__branch", "resume").order_by("-created_at")[:6], many=True).data,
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
    for private in ("contact_name", "contact_phone"):
        data.pop(private)
    if not cp.address_public:
        data["address"] = ""
    data["location"] = map_location(cp)
    data["branches"] = [_branch(b) for b in cp.branches.select_related("city")]
    data["photos"] = [_photo(p) for p in cp.photos.all()]
    data["review_count"] = cp.reviews.filter(is_visible=True).count()
    from .reviews import summary
    data["review_summary"] = summary(cp)
    data.update({
        "average_rating": cp.average_rating,
        "listings": InternshipCardSerializer(
            Internship.objects.live().filter(company=cp).select_related("company", "category", "city", "branch"), many=True).data,
        "reviews": ReviewSerializer(cp.reviews.filter(is_visible=True).select_related("student__user"), many=True).data,
        "can_review": can_review,
        "is_owner": bool(user.is_authenticated and cp.user_id == user.pk),
    })
    return Response(data)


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


# ------------------------------------------------------------------ public map

def map_location(cp):
    """Where to put the company on a map: its exact office pin, else its city centre, else nothing."""
    if cp.latitude is not None and cp.longitude is not None:
        return {"lat": float(cp.latitude), "lng": float(cp.longitude), "precise": True}
    if cp.city_id:
        return {"lat": float(cp.city.latitude), "lng": float(cp.city.longitude), "precise": False}
    return None


@api_view(["GET"])
@permission_classes([AllowAny])
def map_companies(request):
    """Verified, active companies with a location, for the public map.

    Filters: q (company name / tagline), category (slug of an open listing's category),
    hiring=1 (only companies with live internships), city (id).
    """
    live = Internship.objects.live()
    qs = (CompanyProfile.objects
          .filter(is_verified=True, is_suspended=False, user__is_active=True)
          .filter(Q(latitude__isnull=False) | Q(city__isnull=False))
          .select_related("city", "industry")
          .annotate(open_count=Count("internships", filter=Q(internships__in=live), distinct=True),
                    jobs_count=Count("internships", filter=Q(internships__in=live.filter(kind="job")), distinct=True),
                    rating=Avg("reviews__rating", filter=Q(reviews__is_visible=True)),
                    review_count=Count("reviews", filter=Q(reviews__is_visible=True), distinct=True)))
    q = (request.query_params.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(tagline__icontains=q) | Q(industry__name__icontains=q))
    category = request.query_params.get("category")
    if category:
        qs = qs.filter(Q(id__in=live.filter(category__slug=category).values("company_id")) | Q(industry__slug=category))
    city = request.query_params.get("city")
    if city and city.isdigit():
        qs = qs.filter(city_id=int(city))
    if request.query_params.get("hiring") in ("1", "true"):
        qs = qs.filter(open_count__gt=0)
    kind = request.query_params.get("kind")
    if kind == "job":
        qs = qs.filter(jobs_count__gt=0)
    elif kind == "internship":
        qs = qs.filter(id__in=live.filter(kind="internship").values("company_id"))

    companies = list(qs.order_by("-open_count", "name")[:1000])
    top = {}
    for i in (live.filter(company__in=companies).select_related("category", "branch")
              .order_by("company_id", "kind", "-published_at")):
        rows = top.setdefault(i.company_id, [])
        if sum(1 for r in rows if r["kind"] == i.kind) < 5:
            rows.append({"id": i.id, "title": i.title, "slug": i.slug, "kind": i.kind, "category": i.category.name,
                         "work_mode": i.work_mode, "type_label": i.get_internship_type_display(),
                         "pay": i.stipend_display, "is_paid": i.is_paid, "branch_name": i.branch.name if i.branch else None,
                         "stipend_min": i.stipend_min, "stipend_max": i.stipend_max,
                         "salary_min": i.salary_min, "salary_max": i.salary_max})
    photos = {}
    for ph in CompanyPhoto.objects.filter(company__in=companies).order_by("company_id", "order", "created_at"):
        lst = photos.setdefault(ph.company_id, [])
        if len(lst) < 6:
            lst.append(media_url(ph.image))
    branches = {}
    for b in CompanyBranch.objects.filter(company__in=companies).select_related("city"):
        branches.setdefault(b.company_id, []).append(_branch(b))
    results = []
    for cp in companies:
        results.append({
            "id": cp.id, "name": cp.name, "slug": cp.slug, "logo": media_url(cp.logo), "tagline": cp.tagline,
            "industry_name": cp.industry.name if cp.industry else None,
            "city_name": str(cp.city) if cp.city else None,
            "address": cp.address if cp.address_public else "",
            "location": map_location(cp),
            "open_count": cp.open_count,
            "jobs_count": cp.jobs_count,
            "internships_count": cp.open_count - cp.jobs_count,
            "branches": branches.get(cp.id, []),
            "photos": photos.get(cp.id, []),
            "cover_image": media_url(cp.cover_image),
            "average_rating": round(cp.rating, 2) if cp.rating is not None else None,
            "review_count": cp.review_count,
            "internships": top.get(cp.id, []),
        })
    from accounts.api import _public_cache
    return _public_cache(Response({"count": len(results), "results": results}), 60)


# ------------------------------------------------------------------ unclaimed real offices (OpenStreetMap)

def _place(p, detail=False):
    d = {"id": p.id, "name": p.name, "kind": p.kind,
         "category": p.category.name if p.category else None,
         "category_slug": p.category.slug if p.category else None,
         "city_name": str(p.city) if p.city else None, "address": p.address,
         "location": {"lat": float(p.latitude), "lng": float(p.longitude), "precise": True}}
    if detail:
        d["website"] = p.website
    return d


def _bbox(request):
    raw = request.query_params.get("bbox", "")
    try:
        w, s, e, n = (float(x) for x in raw.split(","))
    except ValueError:
        raise ValidationError({"bbox": "Use bbox=west,south,east,north."})
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ValidationError({"bbox": "Invalid bounding box."})
    if (e - w) * (n - s) > 4:  # roughly a 200 km square: keep responses small
        raise ValidationError({"bbox": "Zoom in to see more companies."})
    return w, s, e, n


@api_view(["GET"])
@permission_classes([AllowAny])
def places_map(request):
    """Real offices (not on InternConnect yet) inside the visible map area."""
    w, s, e, n = _bbox(request)
    qs = (CompanyPlace.objects.filter(is_hidden=False, claimed_by__isnull=True,
                                      longitude__gte=w, longitude__lte=e, latitude__gte=s, latitude__lte=n)
          .select_related("category", "city"))
    q = (request.query_params.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(category__name__icontains=q))
    if request.query_params.get("category"):
        qs = qs.filter(category__slug=request.query_params["category"])
    limit = 1500
    rows = list(qs[: limit + 1])
    from accounts.api import _public_cache
    return _public_cache(Response({"results": [_place(p) for p in rows[:limit]], "truncated": len(rows) > limit}), 300)


@api_view(["GET"])
@permission_classes([AllowAny])
def place_detail(request, pk):
    p = get_object_or_404(CompanyPlace.objects.select_related("category", "city"), pk=pk, is_hidden=False,
                          claimed_by__isnull=True)
    d = _place(p, detail=True)
    d["my_claim"] = None
    if has_role(request.user, "company"):
        c = p.claims.filter(company=request.user.company_profile).first()
        d["my_claim"] = c and {"status": c.status, "status_label": c.get_status_display(), "notes": c.reviewer_notes}
    return Response(d)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsCompany])
def place_claim(request, pk):
    p = get_object_or_404(CompanyPlace, pk=pk, is_hidden=False, claimed_by__isnull=True)
    cp = request.user.company_profile
    if p.claims.filter(company=cp, status=PlaceClaim.Status.PENDING).exists():
        raise ValidationError({"detail": "Your claim for this office is already being reviewed."})
    claim = PlaceClaim.objects.create(place=p, company=cp, message=(request.data.get("message") or "").strip()[:1000])
    audit(request, "place.claim_requested", p, claim=str(claim.pk))
    admins = get_user_model().objects.filter(Q(is_staff=True) | Q(role="admin"), is_active=True)
    notify_many(admins, "New company claim to review", f"{cp.name} says it owns “{p.name}” on the map.",
                link="/staff/claims", kind=Notification.Kind.VERIFICATION, email=False)
    return Response({"detail": "Claim sent. Our team will check it and update the map, usually within 2 working days.",
                     "status": claim.status}, status=201)


# ------------------------------------------------------------------ office branches

def _branch(b):
    return {"id": b.id, "name": b.name, "address": b.address, "city": b.city_id, "city_name": str(b.city),
            "location": {"lat": float(b.latitude), "lng": float(b.longitude), "precise": True}}


class BranchSerializer(serializers.ModelSerializer):
    city = serializers.PrimaryKeyRelatedField(queryset=City.objects.all())

    class Meta:
        model = CompanyBranch
        fields = ["name", "address", "city", "latitude", "longitude"]

    def validate(self, attrs):
        lat = attrs.get("latitude", getattr(self.instance, "latitude", None))
        lng = attrs.get("longitude", getattr(self.instance, "longitude", None))
        if lat is None or lng is None or not (INDIA_BOUNDS[0] <= float(lat) <= INDIA_BOUNDS[2]
                                              and INDIA_BOUNDS[1] <= float(lng) <= INDIA_BOUNDS[3]):
            raise serializers.ValidationError({"latitude": "Drop the office pin on the map (inside India)."})
        company = self.context["company"]
        name = attrs.get("name", getattr(self.instance, "name", ""))
        dup = CompanyBranch.objects.filter(company=company, name__iexact=name)
        if self.instance:
            dup = dup.exclude(pk=self.instance.pk)
        if dup.exists():
            raise serializers.ValidationError({"name": "You already have an office with this name."})
        return attrs


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated, IsCompany])
def branches(request):
    cp = request.user.company_profile
    if request.method == "POST":
        if cp.branches.count() >= 50:
            raise ValidationError({"detail": "You can list up to 50 offices."})
        ser = BranchSerializer(data=request.data, context={"company": cp})
        ser.is_valid(raise_exception=True)
        b = ser.save(company=cp)
        audit(request, "company.branch_created", b)
        return Response(_branch(b), status=201)
    return Response({"results": [_branch(b) for b in cp.branches.select_related("city")]})


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated, IsCompany])
def branch_detail(request, pk):
    b = get_object_or_404(CompanyBranch, pk=pk, company=request.user.company_profile)
    if request.method == "DELETE":
        audit(request, "company.branch_deleted", b)
        b.delete()  # listings keep their city; their branch link is cleared
        return Response(status=204)
    ser = BranchSerializer(b, data=request.data, partial=True, context={"company": b.company})
    ser.is_valid(raise_exception=True)
    b = ser.save()
    # Keep on-site listings at this office in sync with its city/address.
    b.listings.exclude(work_mode="remote").update(city=b.city)
    return Response(_branch(b))


# ------------------------------------------------------------------ cover image & photo gallery

MAX_PHOTOS = 24


def _photo(p):
    return {"id": p.id, "url": media_url(p.image), "caption": p.caption, "kind": p.kind,
            "kind_label": p.get_kind_display(), "order": p.order}


def _clean_or_400(upload, field):
    if not upload:
        raise ValidationError({field: "Choose an image."})
    try:
        return clean_photo(upload)
    except DjangoValidationError as exc:
        raise ValidationError({field: exc.messages})


@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated, IsCompany])
@parser_classes([MultiPartParser, FormParser])
def cover(request):
    cp = _company(request)
    if cp.cover_image:
        cp.cover_image.delete(save=False)
    if request.method == "POST":
        cp.cover_image.save("cover.jpg", _clean_or_400(request.FILES.get("image"), "image"), save=False)
    cp.save(update_fields=["cover_image", "updated_at"])
    return Response(CompanyProfileSerializer(cp).data)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated, IsCompany])
@parser_classes([MultiPartParser, FormParser])
def photos(request):
    cp = _company(request)
    if request.method == "POST":
        files = request.FILES.getlist("images")
        if not files:
            raise ValidationError({"images": "Choose at least one photo."})
        if cp.photos.count() + len(files) > MAX_PHOTOS:
            raise ValidationError({"images": f"You can show up to {MAX_PHOTOS} photos."})
        kind = request.data.get("kind") if request.data.get("kind") in CompanyPhoto.Kind.values else "office"
        cleaned = [_clean_or_400(f, "images") for f in files]  # validate all before saving any
        start = cp.photos.count()
        for i, content in enumerate(cleaned):
            p = CompanyPhoto(company=cp, kind=kind, order=start + i,
                             caption=(request.data.get("caption") or "").strip()[:140])
            p.image.save("photo.jpg", content, save=True)
        audit(request, "company.photos_added", cp, count=len(cleaned))
    return Response({"results": [_photo(p) for p in cp.photos.all()]}, status=201 if request.method == "POST" else 200)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated, IsCompany])
def photo_detail(request, pk):
    p = get_object_or_404(CompanyPhoto, pk=pk, company=_company(request))
    if request.method == "DELETE":
        p.image.delete(save=False)
        p.delete()
        return Response(status=204)
    if "caption" in request.data:
        p.caption = (request.data.get("caption") or "").strip()[:140]
    if request.data.get("kind") in CompanyPhoto.Kind.values:
        p.kind = request.data["kind"]
    if "order" in request.data:
        try:
            p.order = max(0, int(request.data["order"]))
        except (TypeError, ValueError):
            raise ValidationError({"order": "Use a number."})
    p.save()
    return Response(_photo(p))
