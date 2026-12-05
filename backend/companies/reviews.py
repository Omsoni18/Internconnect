"""InternConnect company reviews.

Rules (anti-fraud):
- Only students who applied to the company can review it, once per company.
- Each review shows how far the reviewer got (applied / interviewed / selected) from their
  real applications, so readers can weigh it.
- Authors may edit within EDIT_WINDOW_DAYS; companies reply publicly once per review.
- Anyone signed in can report a review; REPORTS_TO_HIDE open reports hide it until an admin decides.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from applications.models import Application
from core.audit import audit
from core.media import media_url
from core.pagination import StandardPagination
from core.permissions import has_role
from notifications.models import Notification
from notifications.services import notify

from .models import CompanyProfile, Review, ReviewReport, ReviewResponse, ReviewVote

EDIT_WINDOW_DAYS = 30
REPORTS_TO_HIDE = 3
CATEGORY_KEYS = [k for k, _ in Review.CATEGORIES]
SORTS = {"recent": ["-created_at"], "helpful": ["-helpful_count", "-created_at"],
         "highest": ["-rating", "-created_at"], "lowest": ["rating", "-created_at"]}


def association_for(student, company):
    statuses = set(Application.objects.filter(student=student, internship__company=company)
                   .values_list("status", flat=True))
    if not statuses:
        return None
    if "selected" in statuses:
        return Review.Association.SELECTED
    if statuses & {"interview", "shortlisted"} or Application.objects.filter(
            student=student, internship__company=company, interviews__isnull=False).exists():
        return Review.Association.INTERVIEWED
    return Review.Association.APPLIED


def summary(company):
    """Overall average, distribution and per-category averages of visible reviews."""
    qs = company.reviews.filter(is_visible=True)
    agg = qs.aggregate(avg=Avg("rating"), n=Count("id"), **{k: Avg(k) for k in CATEGORY_KEYS})
    dist = {str(i): 0 for i in range(5, 0, -1)}
    for row in qs.values("rating").annotate(n=Count("id")):
        dist[str(row["rating"])] = row["n"]
    return {
        "average": round(agg["avg"], 2) if agg["avg"] is not None else None,
        "count": agg["n"],
        "distribution": dist,
        "categories": [{"key": k, "label": label, "average": round(agg[k], 2) if agg[k] is not None else None}
                       for k, label in Review.CATEGORIES],
    }


class ReviewWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Review
        fields = ["rating", "title", "body"] + CATEGORY_KEYS
        extra_kwargs = {k: {"required": False, "allow_null": True} for k in CATEGORY_KEYS}

    def validate(self, attrs):
        for k in ["title", "body"]:
            if k in attrs:
                attrs[k] = attrs[k].strip()
                if not attrs[k]:
                    raise ValidationError({k: "This field may not be blank."})
        return attrs


def _review(r, user=None, voted=frozenset()):
    resp = getattr(r, "response", None)
    is_author = bool(user and user.is_authenticated and r.student.user_id == user.pk)
    return {
        "id": r.id, "rating": r.rating, "title": r.title, "body": r.body,
        "categories": {k: getattr(r, k) for k in CATEGORY_KEYS},
        "author": r.student.user.get_short_name(), "association": r.association,
        "association_label": r.get_association_display(),
        "helpful_count": r.helpful_count, "voted": r.id in voted,
        "created_at": r.created_at, "edited_at": r.edited_at,
        "is_author": is_author,
        "can_edit": is_author and r.created_at >= timezone.now() - timedelta(days=EDIT_WINDOW_DAYS),
        "response": {"body": resp.body, "created_at": resp.created_at, "updated_at": resp.updated_at} if resp else None,
        "photos": [{"id": p.pk, "url": media_url(p.image)} for p in r.photos.all()],
    }


def _company_or_404(slug):
    cp = get_object_or_404(CompanyProfile.objects.select_related("user"), slug=slug)
    if not cp.user.is_active or cp.is_suspended:
        raise PermissionDenied("This company isn't available.")
    return cp


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def company_reviews(request, slug):
    cp = _company_or_404(slug)
    user = request.user
    if request.method == "POST":
        if not user.is_authenticated:
            raise PermissionDenied("Sign in to write a review.")
        if not has_role(user, "student"):
            raise ValidationError({"detail": "Only students can review companies."})
        from core import turnstile
        turnstile.verify(request, "review")
        sp = user.student_profile
        assoc = association_for(sp, cp)
        if assoc is None:
            raise ValidationError({"detail": "You can review a company after applying to one of its internships or jobs."})
        ser = ReviewWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                r = ser.save(student=sp, company=cp, association=assoc)
        except IntegrityError:
            raise ValidationError({"detail": "You've already reviewed this company. You can edit your review instead."})
        audit(request, "review.created", r, rating=r.rating)
        notify(cp.user, f"New {r.rating}★ review on InternConnect", f"“{r.title}” – reply publicly from your company page.",
               link=f"/companies/{cp.slug}#reviews", kind=Notification.Kind.SYSTEM)
        return Response(_review(r, user), status=201)

    qs = cp.reviews.filter(is_visible=True).select_related("student__user", "response").prefetch_related("photos")
    stars = request.query_params.get("stars")
    if stars in {"1", "2", "3", "4", "5"}:
        qs = qs.filter(rating=int(stars))
    if request.query_params.get("experience") in Review.Association.values:
        qs = qs.filter(association=request.query_params["experience"])
    qs = qs.order_by(*SORTS.get(request.query_params.get("sort"), SORTS["recent"]))
    p = StandardPagination()
    p.page_size = 10
    page = p.paginate_queryset(qs, request)
    voted = set(ReviewVote.objects.filter(user=user, review__in=page).values_list("review_id", flat=True)) \
        if user.is_authenticated else set()
    resp = p.get_paginated_response([_review(r, user, voted) for r in page])
    resp.data["summary"] = summary(cp)
    mine = None
    can_review = False
    if has_role(user, "student"):
        own = cp.reviews.filter(student=user.student_profile).select_related("student__user", "response").first()
        mine = _review(own, user) if own else None
        can_review = own is None and association_for(user.student_profile, cp) is not None
    resp.data.update({"mine": mine, "can_review": can_review,
                      "is_owner": bool(user.is_authenticated and cp.user_id == user.pk)})
    return resp


def _own_review(request, pk):
    r = get_object_or_404(Review.objects.select_related("student__user", "company__user"), pk=pk)
    if r.student.user_id != request.user.pk:
        raise PermissionDenied("You can only change your own review.")
    return r


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def review_detail(request, pk):
    r = _own_review(request, pk)
    if request.method == "DELETE":
        audit(request, "review.deleted", r)
        r.delete()
        return Response(status=204)
    if r.created_at < timezone.now() - timedelta(days=EDIT_WINDOW_DAYS):
        raise PermissionDenied(f"Reviews can be edited for {EDIT_WINDOW_DAYS} days after posting.")
    ser = ReviewWriteSerializer(r, data=request.data, partial=True)
    ser.is_valid(raise_exception=True)
    r = ser.save(edited_at=timezone.now())
    audit(request, "review.edited", r)
    return Response(_review(r, request.user))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def review_helpful(request, pk):
    r = get_object_or_404(Review, pk=pk, is_visible=True)
    if r.student.user_id == request.user.pk:
        raise ValidationError({"detail": "You can't vote on your own review."})
    deleted, _ = ReviewVote.objects.filter(review=r, user=request.user).delete()
    if not deleted:
        ReviewVote.objects.create(review=r, user=request.user)
    Review.objects.filter(pk=r.pk).update(helpful_count=F("helpful_count") + (-1 if deleted else 1))
    r.refresh_from_db(fields=["helpful_count"])
    return Response({"voted": not deleted, "helpful_count": r.helpful_count})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def review_report(request, pk):
    r = get_object_or_404(Review, pk=pk)
    reason = request.data.get("reason")
    if reason not in ReviewReport.Reason.values:
        raise ValidationError({"reason": "Choose a reason."})
    try:
        with transaction.atomic():
            ReviewReport.objects.create(review=r, reporter=request.user, reason=reason,
                                        details=(request.data.get("details") or "").strip()[:1000])
    except IntegrityError:
        raise ValidationError({"detail": "You've already reported this review."})
    open_reports = r.reports.filter(status=ReviewReport.Status.OPEN).count()
    if open_reports >= REPORTS_TO_HIDE and r.is_visible:
        r.is_visible, r.moderation_note = False, "Hidden automatically after several reports, pending review."
        r.save(update_fields=["is_visible", "moderation_note", "updated_at"])
        audit(None, "review.auto_hidden", r)
    audit(request, "review.reported", r, reason=reason)
    return Response({"detail": "Thanks – our trust & safety team will look at this review."}, status=201)


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def review_response(request, pk):
    r = get_object_or_404(Review.objects.select_related("company", "student__user"), pk=pk)
    if not (has_role(request.user, "company") and r.company.user_id == request.user.pk):
        raise PermissionDenied("Only the reviewed company can reply.")
    existing = getattr(r, "response", None) if hasattr(r, "response") else None
    if request.method == "DELETE":
        if existing:
            existing.delete()
        return Response(status=204)
    body = (request.data.get("body") or "").strip()
    if not body:
        raise ValidationError({"body": "Write a reply."})
    if len(body) > 1500:
        raise ValidationError({"body": "Keep replies under 1,500 characters."})
    if existing:
        existing.body = body
        existing.save()
    else:
        ReviewResponse.objects.create(review=r, body=body, author=request.user)
        notify(r.student.user, f"{r.company.name} replied to your review", body[:200],
               link=f"/companies/{r.company.slug}#reviews", kind=Notification.Kind.SYSTEM)
    audit(request, "review.responded", r)
    r = Review.objects.select_related("student__user", "response").get(pk=r.pk)
    return Response(_review(r, request.user))
