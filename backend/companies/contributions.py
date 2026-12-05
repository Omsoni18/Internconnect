"""Community map contributions (suggest a missing company, a branch, a location fix or report wrong
information) and workplace photos on reviews.

Contributions are only suggestions: nothing on the map changes until an admin approves. Approving a
location fix for an OpenStreetMap office moves that office's pin; everything else is applied by the
admin by hand (the decision is recorded and the contributor is notified).
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core import turnstile
from core.audit import audit
from core.media import media_url
from core.permissions import IsPlatformAdmin
from core.validators import clean_photo
from notifications.models import Notification
from notifications.services import notify

from .models import CompanyPlace, CompanyProfile, MapContribution, Review, ReviewPhoto


class ContributionThrottle(ScopedRateThrottle):
    scope = "contribution"


class ContributionSerializer(serializers.ModelSerializer):
    company = serializers.SlugRelatedField(slug_field="slug", queryset=CompanyProfile.objects.filter(is_verified=True, is_suspended=False),
                                           required=False, allow_null=True)
    place = serializers.PrimaryKeyRelatedField(queryset=CompanyPlace.objects.filter(is_hidden=False), required=False, allow_null=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = MapContribution
        fields = ["id", "kind", "kind_label", "company", "place", "name", "address", "latitude", "longitude", "website",
                  "details", "status", "status_label", "reviewer_notes", "created_at"]
        read_only_fields = ["status", "reviewer_notes", "created_at"]

    def validate(self, attrs):
        kind = attrs["kind"]
        lat, lng = attrs.get("latitude"), attrs.get("longitude")
        if (lat is None) != (lng is None):
            raise ValidationError({"latitude": "Pick the spot on the map or from the list."})
        if lat is not None and not (6.0 <= float(lat) <= 37.6 and 68.0 <= float(lng) <= 97.5):
            raise ValidationError({"latitude": "Only places in India are supported."})
        if kind == "missing_company" and not (attrs.get("name") and lat is not None):
            raise ValidationError({"name": "Give the company's name and where it is."})
        if kind == "branch" and not (attrs.get("company") and attrs.get("name") and lat is not None):
            raise ValidationError({"name": "Choose the company, name the office and pick where it is."})
        if kind == "location" and not ((attrs.get("company") or attrs.get("place")) and lat is not None):
            raise ValidationError({"latitude": "Pick the correct spot for this office."})
        if kind == "incorrect" and not ((attrs.get("company") or attrs.get("place")) and attrs.get("details", "").strip()):
            raise ValidationError({"details": "Tell us what is wrong."})
        return attrs


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([ContributionThrottle])
def contribute(request):
    turnstile.verify(request, "contribution")
    s = ContributionSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    dup = MapContribution.objects.filter(contributor=request.user, kind=s.validated_data["kind"], status="pending",
                                         company=s.validated_data.get("company"), place=s.validated_data.get("place"),
                                         name=s.validated_data.get("name", ""))
    if dup.exists():
        raise ValidationError({"detail": "You've already sent this suggestion; it's waiting for review."})
    c = s.save(contributor=request.user)
    return Response(ContributionSerializer(c).data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_contributions(request):
    qs = MapContribution.objects.filter(contributor=request.user).select_related("company")[:100]
    return Response({"results": ContributionSerializer(qs, many=True).data})


# ------------------------------------------------------------------ admin moderation

def _admin_row(c):
    row = ContributionSerializer(c).data
    row.update({"contributor": c.contributor.email, "company_name": c.company.name if c.company_id else "",
                "place_name": c.place.name if c.place_id else "",
                "current": ({"lat": float(c.place.latitude), "lng": float(c.place.longitude)} if c.place_id else None)})
    return row


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def admin_contributions(request):
    qs = MapContribution.objects.select_related("contributor", "company", "place")
    st = request.query_params.get("status", "pending")
    if st in MapContribution.Status.values:
        qs = qs.filter(status=st)
    return Response({"results": [_admin_row(c) for c in qs[:200]]})


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def admin_contribution_decide(request, pk):
    c = get_object_or_404(MapContribution.objects.select_related("contributor", "place"), pk=pk)
    if c.status != "pending":
        raise ValidationError({"detail": "This suggestion has already been reviewed."})
    decision, notes = request.data.get("decision"), (request.data.get("notes") or "").strip()[:1000]
    if decision not in ("approve", "reject"):
        raise ValidationError({"decision": "Choose approve or reject."})
    if decision == "reject" and not notes:
        raise ValidationError({"notes": "Tell the contributor why."})
    if decision == "approve" and c.kind == "location" and c.place_id:
        c.place.latitude, c.place.longitude = c.latitude, c.longitude
        c.place.save(update_fields=["latitude", "longitude", "updated_at"])
    c.status = "approved" if decision == "approve" else "rejected"
    c.reviewer_notes, c.reviewed_by, c.reviewed_at = notes, request.user, timezone.now()
    c.save()
    audit(request, f"admin.contribution_{decision}d", c, kind=c.kind)
    notify(c.contributor, "Thanks for improving the map" if decision == "approve" else "Map suggestion not approved",
           f"Your suggestion ({c.get_kind_display().lower()}) was {'approved' if decision == 'approve' else 'not approved'}."
           + (f" {notes}" if notes else ""), link="/map", kind=Notification.Kind.SYSTEM, sender=request.user)
    return Response(_admin_row(c))


# ------------------------------------------------------------------ review photos

def photo_urls(review):
    return [{"id": p.pk, "url": media_url(p.image)} for p in review.photos.all()]


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def review_photo_add(request, pk):
    r = get_object_or_404(Review, pk=pk, student__user=request.user)
    if r.photos.count() >= ReviewPhoto.MAX_PER_REVIEW:
        raise ValidationError({"image": f"Up to {ReviewPhoto.MAX_PER_REVIEW} photos per review."})
    upload = request.FILES.get("image")
    if not upload:
        raise ValidationError({"image": "Choose a photo."})
    try:
        image = clean_photo(upload)
    except DjangoValidationError as exc:
        raise ValidationError({"image": exc.messages})
    p = ReviewPhoto.objects.create(review=r, image=image)
    return Response({"id": p.pk, "url": media_url(p.image)}, status=201)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def review_photo_delete(request, pk, photo_id):
    p = get_object_or_404(ReviewPhoto, pk=photo_id, review__pk=pk, review__student__user=request.user)
    p.image.delete(save=False)
    p.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
