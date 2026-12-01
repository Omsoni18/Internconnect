"""Staff operations API (/api/v1/admin/...)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from applications.models import Application
from companies.models import CompanyProfile, CompanyVerification, PlaceClaim, Review, ReviewReport
from core.audit import audit
from core.models import AuditLog, Report
from core.pagination import StandardPagination
from core.permissions import IsPlatformAdmin
from internships.models import Category, Internship
from internships.serializers import CategorySerializer
from notifications.models import Notification
from notifications.services import notify

User = get_user_model()


def _paginate(request, qs, rows_fn):
    p = StandardPagination()
    p.page_size = 25
    page = p.paginate_queryset(qs, request)
    return p.get_paginated_response([rows_fn(o) for o in page])


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def stats(request):
    now = timezone.now()
    week = now - timedelta(days=7)
    users = User.objects.all()
    by_day = dict(users.filter(date_joined__gte=now - timedelta(days=13)).annotate(day=TruncDate("date_joined"))
                  .values_list("day").annotate(n=Count("id")))
    days = [timezone.localdate() - timedelta(days=i) for i in range(13, -1, -1)]
    app_counts = dict(Application.objects.values_list("status").annotate(n=Count("id")))
    return Response({
        "students": users.filter(role="student").count(),
        "companies": users.filter(role="company").count(),
        "new_users_week": users.filter(date_joined__gte=week).count(),
        "verified_companies": CompanyProfile.objects.filter(is_verified=True).count(),
        "pending_verifications": CompanyVerification.objects.filter(status="pending").count(),
        "live_internships": Internship.objects.live().count(),
        "flagged_internships": Internship.objects.filter(moderation="flagged").count(),
        "applications": sum(app_counts.values()),
        "applications_week": Application.objects.filter(created_at__gte=week).count(),
        "open_reports": Report.objects.filter(status="open").count(),
        "signups": [{"day": d, "count": by_day.get(d, 0)} for d in days],
        "applications_by_status": [{"status": v, "label": l, "count": app_counts.get(v, 0)}
                                   for v, l in Application.Status.choices],
        "top_categories": list(Category.objects.annotate(n=Count("internships")).order_by("-n")
                               .values("name", "n")[:6]),
        "recent_logs": [_log(l) for l in AuditLog.objects.select_related("actor")[:10]],
    })


def _log(l):
    return {"id": l.id, "created_at": l.created_at, "action": l.action, "actor": str(l.actor) if l.actor else None,
            "target": l.target_repr, "metadata": l.metadata, "ip": l.ip_address}


# ------------------------------------------------------------------ users


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def users(request):
    qs = User.objects.all()
    p = request.query_params
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(email__icontains=q) | Q(full_name__icontains=q) | Q(phone__icontains=q))
    if p.get("role") in User.Role.values:
        qs = qs.filter(role=p["role"])
    if p.get("state") == "inactive":
        qs = qs.filter(is_active=False)
    elif p.get("state") == "active":
        qs = qs.filter(is_active=True)
    return _paginate(request, qs, lambda u: {
        "id": str(u.id), "email": u.email, "phone": u.phone, "full_name": u.get_full_name(), "role": u.role,
        "role_label": u.get_role_display() if u.role else "", "is_staff": u.is_staff, "is_superuser": u.is_superuser,
        "is_active": u.is_active, "date_joined": u.date_joined, "last_login": u.last_login,
    })


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def user_toggle(request, pk):
    u = get_object_or_404(User, pk=pk)
    if u == request.user or (u.is_superuser and not request.user.is_superuser):
        raise PermissionDenied("You can't change this account.")
    u.is_active = not u.is_active
    u.save(update_fields=["is_active"])
    if not u.is_active and u.is_company and hasattr(u, "company_profile"):
        u.company_profile.internships.filter(status="published").update(status="closed", closed_at=timezone.now())
    audit(request, "admin.user_activated" if u.is_active else "admin.user_deactivated", u)
    return Response({"id": str(u.id), "is_active": u.is_active})


# ------------------------------------------------------------------ verifications


def _verification(v, detail=False):
    d = {"id": str(v.id), "company": {"id": str(v.company.id), "name": v.company.name, "slug": v.company.slug},
         "legal_name": v.legal_name, "document_type": v.document_type,
         "document_type_label": v.get_document_type_display(), "status": v.status,
         "status_label": v.get_status_display(), "created_at": v.created_at}
    if detail:
        c = v.company
        d.update({"gstin": v.gstin, "cin": v.cin, "official_email": v.official_email,
                  "reviewer_notes": v.reviewer_notes, "reviewed_at": v.reviewed_at,
                  "reviewed_by": str(v.reviewed_by) if v.reviewed_by else None,
                  "account_email": c.user.email or c.user.phone, "website": c.website,
                  "city": str(c.city) if c.city else None})
    return d


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def verifications(request):
    qs = CompanyVerification.objects.select_related("company")
    status = request.query_params.get("status", "pending")
    if status in CompanyVerification.Status.values:
        qs = qs.filter(status=status)
    return _paginate(request, qs, _verification)


@api_view(["GET", "POST"])
@permission_classes([IsPlatformAdmin])
def verification_detail(request, pk):
    v = get_object_or_404(CompanyVerification.objects.select_related("company__user", "company__city",
                                                                     "reviewed_by"), pk=pk)
    if request.method == "POST":
        if v.status != "pending":
            raise ValidationError({"detail": "This request has already been reviewed."})
        decision, notes = request.data.get("decision"), (request.data.get("notes") or "").strip()[:1000]
        if decision not in ("approve", "reject"):
            raise ValidationError({"decision": "Choose approve or reject."})
        if decision == "reject" and not notes:
            raise ValidationError({"notes": "Explain why the verification was rejected."})
        v.status = "approved" if decision == "approve" else "rejected"
        v.reviewer_notes, v.reviewed_by, v.reviewed_at = notes, request.user, timezone.now()
        v.save()
        c = v.company
        c.is_verified = decision == "approve"
        c.save(update_fields=["is_verified", "updated_at"])
        audit(request, f"admin.verification_{decision}d", c, verification=str(v.pk))
        if decision == "approve":
            notify(c.user, "Your company is verified ✓", "You can now publish internship listings on InternConnect.",
                   link="/company/internships", kind=Notification.Kind.VERIFICATION, sender=request.user)
        else:
            notify(c.user, "Company verification needs attention",
                   f"Your verification was not approved. Reason: {notes}\nYou can resubmit corrected documents.",
                   link="/company/verification", kind=Notification.Kind.VERIFICATION, sender=request.user)
    return Response(_verification(v, detail=True))


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def verification_document(request, pk):
    v = get_object_or_404(CompanyVerification.objects.select_related("company"), pk=pk)
    audit(request, "admin.verification_document_viewed", v.company)
    try:
        fh = v.document.open("rb")
    except FileNotFoundError:
        raise Http404
    ext = v.document.name.rsplit(".", 1)[-1] if "." in v.document.name else "bin"
    resp = FileResponse(fh, as_attachment=True, filename=f"verification-{v.company.slug}.{ext}")
    resp["Cache-Control"] = "private, no-store"
    return resp


# ------------------------------------------------------------------ companies


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def companies(request):
    qs = CompanyProfile.objects.select_related("user", "city").annotate(
        n_listings=Count("internships", distinct=True),
        n_reports=Count("reports", filter=Q(reports__status="open"), distinct=True),
    ).order_by("name")
    p = request.query_params
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(name__icontains=q) | Q(user__email__icontains=q))
    flt = p.get("filter")
    if flt == "reported":
        qs = qs.filter(n_reports__gt=0).order_by("-n_reports")
    elif flt == "unverified":
        qs = qs.filter(is_verified=False)
    elif flt == "suspended":
        qs = qs.filter(is_suspended=True)
    return _paginate(request, qs, lambda c: {
        "id": str(c.id), "name": c.name, "slug": c.slug, "account": c.user.email or c.user.phone,
        "city": c.city.name if c.city else None, "is_verified": c.is_verified, "is_suspended": c.is_suspended,
        "n_listings": c.n_listings, "n_reports": c.n_reports,
    })


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def company_suspend(request, pk):
    c = get_object_or_404(CompanyProfile.objects.select_related("user"), pk=pk)
    c.is_suspended = not c.is_suspended
    c.save(update_fields=["is_suspended", "updated_at"])
    if c.is_suspended:
        c.internships.filter(status="published").update(status="closed", closed_at=timezone.now())
        notify(c.user, "Your company account has been suspended",
               "Your listings are hidden while our team investigates reports. Contact support to appeal.",
               kind=Notification.Kind.SYSTEM, sender=request.user)
    audit(request, "admin.company_suspended" if c.is_suspended else "admin.company_unsuspended", c)
    return Response({"id": str(c.id), "is_suspended": c.is_suspended})


# ------------------------------------------------------------------ categories


class CategoryAdminSerializer(CategorySerializer):
    n = serializers.IntegerField(read_only=True)

    class Meta(CategorySerializer.Meta):
        fields = CategorySerializer.Meta.fields + ["n"]


class CategoryAdminViewSet(viewsets.ModelViewSet):
    permission_classes = [IsPlatformAdmin]
    serializer_class = CategoryAdminSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        return Category.objects.annotate(n=Count("internships")).order_by("order", "name")

    def perform_create(self, serializer):
        audit(self.request, "admin.category_saved", serializer.save())

    def perform_update(self, serializer):
        audit(self.request, "admin.category_saved", serializer.save())


# ------------------------------------------------------------------ listing moderation


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def listings(request):
    qs = Internship.objects.select_related("company", "city", "category").annotate(
        n_reports=Count("reports", filter=Q(reports__status="open"), distinct=True),
        n_apps=Count("applications", distinct=True),
    )
    p = request.query_params
    mod = p.get("moderation", "flagged")
    if mod in Internship.Moderation.values:
        qs = qs.filter(moderation=mod)
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(title__icontains=q) | Q(company__name__icontains=q))
    qs = qs.order_by("-n_reports", "-created_at")
    return _paginate(request, qs, lambda i: {
        "id": str(i.id), "title": i.title, "company": i.company.name, "company_verified": i.company.is_verified,
        "status": i.status, "status_label": i.get_status_display(), "moderation": i.moderation,
        "moderation_note": i.moderation_note, "stipend": i.stipend_display, "n_reports": i.n_reports,
        "n_apps": i.n_apps, "created_at": i.created_at,
    })


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def listing_moderate(request, pk):
    obj = get_object_or_404(Internship.objects.select_related("company__user"), pk=pk)
    action, note = request.data.get("action"), (request.data.get("notes") or "")[:500]
    if action == "approve":
        obj.moderation, obj.moderation_note = "approved", note
    elif action == "remove":
        obj.moderation, obj.moderation_note = "removed", note or "Removed for violating guidelines."
        notify(obj.company.user, f"Listing removed: {obj.title}",
               f"An admin removed this listing. Reason: {obj.moderation_note}", link="/company/internships",
               kind=Notification.Kind.LISTING, sender=request.user)
    elif action == "flag":
        obj.moderation, obj.moderation_note = "flagged", note
    else:
        raise ValidationError({"action": "Choose approve, flag or remove."})
    obj.save(update_fields=["moderation", "moderation_note", "updated_at"])
    if action in ("approve", "remove"):
        obj.reports.filter(status="open").update(
            status="resolved" if action == "remove" else "dismissed", resolved_by=request.user,
            resolved_at=timezone.now(), resolution_notes=f"Listing {action}d. {note}".strip())
    audit(request, f"admin.listing_{action}", obj, note=note)
    return Response({"id": str(obj.id), "moderation": obj.moderation})


# ------------------------------------------------------------------ applications, reports, audit


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def applications(request):
    qs = Application.objects.select_related("student__user", "internship__company")
    p = request.query_params
    if p.get("status") in Application.Status.values:
        qs = qs.filter(status=p["status"])
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(internship__title__icontains=q) | Q(internship__company__name__icontains=q)
                       | Q(student__user__full_name__icontains=q) | Q(student__user__email__icontains=q))
    return _paginate(request, qs, lambda a: {
        "id": str(a.id), "student": a.student.user.get_full_name(), "student_email": a.student.user.email,
        "internship": {"id": str(a.internship.id), "title": a.internship.title, "slug": a.internship.slug},
        "company": a.internship.company.name, "status": a.status, "status_label": a.get_status_display(),
        "created_at": a.created_at,
    })


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def reports(request):
    qs = Report.objects.select_related("reporter", "company", "internship__company", "resolved_by")
    p = request.query_params
    status = p.get("status", "open")
    if status in Report.Status.values:
        qs = qs.filter(status=status)
    if p.get("target") in Report.TargetType.values:
        qs = qs.filter(target_type=p["target"])
    return _paginate(request, qs, lambda r: {
        "id": str(r.id), "target_type": r.target_type, "reason": r.reason, "reason_label": r.get_reason_display(),
        "description": r.description, "status": r.status, "status_label": r.get_status_display(),
        "reporter": str(r.reporter), "created_at": r.created_at, "resolution_notes": r.resolution_notes,
        "resolved_by": str(r.resolved_by) if r.resolved_by else None,
        "company": {"name": r.company.name, "slug": r.company.slug} if r.company else None,
        "internship": {"id": str(r.internship.id), "title": r.internship.title, "slug": r.internship.slug,
                       "company": r.internship.company.name} if r.internship else None,
    })


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def report_resolve(request, pk):
    r = get_object_or_404(Report, pk=pk)
    action = request.data.get("action")
    if action not in ("resolve", "dismiss"):
        raise ValidationError({"action": "Choose resolve or dismiss."})
    r.status = "resolved" if action == "resolve" else "dismissed"
    r.resolution_notes = (request.data.get("notes") or "")[:1000]
    r.resolved_by, r.resolved_at = request.user, timezone.now()
    r.save()
    audit(request, f"admin.report_{action}d", r)
    notify(r.reporter, "Update on your report",
           "Thanks for helping keep InternConnect safe. Our team has reviewed your report"
           + (" and taken action." if action == "resolve" else "."), kind=Notification.Kind.SYSTEM, email=False)
    return Response({"id": str(r.id), "status": r.status})


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def audit_logs(request):
    qs = AuditLog.objects.select_related("actor")
    p = request.query_params
    if action := p.get("action", "").strip():
        qs = qs.filter(action__startswith=action)
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(actor__email__icontains=q) | Q(target_repr__icontains=q) | Q(ip_address__startswith=q))
    resp = _paginate(request, qs, _log)
    resp.data["actions"] = list(AuditLog.objects.values_list("action", flat=True).distinct().order_by("action")[:200])
    return resp


# ------------------------------------------------------------------ map place claims

def _claim(c):
    p, co = c.place, c.company
    return {"id": c.id, "status": c.status, "status_label": c.get_status_display(), "message": c.message,
            "reviewer_notes": c.reviewer_notes, "created_at": c.created_at, "reviewed_at": c.reviewed_at,
            "place": {"id": p.id, "name": p.name, "address": p.address, "city": str(p.city) if p.city else None,
                      "category": p.category.name if p.category else None, "website": p.website,
                      "osm_url": f"https://www.openstreetmap.org/{p.osm_type}/{p.osm_id}",
                      "lat": float(p.latitude), "lng": float(p.longitude)},
            "company": {"id": co.id, "name": co.name, "slug": co.slug, "is_verified": co.is_verified,
                        "website": co.website, "account": co.user.email or co.user.phone,
                        "city": str(co.city) if co.city else None}}


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def place_claims(request):
    qs = PlaceClaim.objects.select_related("place__city", "place__category", "company__user", "company__city")
    status = request.query_params.get("status", "pending")
    if status in PlaceClaim.Status.values:
        qs = qs.filter(status=status)
    return _paginate(request, qs, _claim)


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def place_claim_decide(request, pk):
    c = get_object_or_404(PlaceClaim.objects.select_related("place", "company__user"), pk=pk)
    if c.status != PlaceClaim.Status.PENDING:
        raise ValidationError({"detail": "This claim has already been reviewed."})
    decision, notes = request.data.get("decision"), (request.data.get("notes") or "").strip()[:1000]
    if decision not in ("approve", "reject"):
        raise ValidationError({"decision": "Choose approve or reject."})
    if decision == "reject" and not notes:
        raise ValidationError({"notes": "Explain why the claim was rejected."})
    place, co, now = c.place, c.company, timezone.now()
    if decision == "approve":
        if place.claimed_by_id:
            raise ValidationError({"detail": "This office has already been claimed."})
        place.claimed_by, place.is_hidden = co, True
        place.save(update_fields=["claimed_by", "is_hidden", "updated_at"])
        # Use the real office pin/address for the company if it hasn't set its own.
        fields = []
        if co.latitude is None:
            co.latitude, co.longitude = place.latitude, place.longitude
            fields += ["latitude", "longitude"]
        if not co.address and place.address:
            co.address = place.address
            fields.append("address")
        if fields:
            co.save(update_fields=fields + ["updated_at"])
        others = PlaceClaim.objects.filter(place=place, status=PlaceClaim.Status.PENDING).exclude(pk=c.pk)
        for o in others.select_related("company__user"):
            o.status, o.reviewer_notes, o.reviewed_by, o.reviewed_at = "rejected", "Another company's claim was approved.", request.user, now
            o.save()
            notify(o.company.user, "Map claim not approved", f"Your claim for “{place.name}” was not approved.",
                   link="/map", kind=Notification.Kind.VERIFICATION, sender=request.user)
    c.status = "approved" if decision == "approve" else "rejected"
    c.reviewer_notes, c.reviewed_by, c.reviewed_at = notes, request.user, now
    c.save()
    audit(request, f"admin.place_claim_{decision}d", place, company=str(co.pk))
    if decision == "approve":
        notify(co.user, "Your office is now on the map ✓",
               f"“{place.name}” now shows your InternConnect profile, listings and reviews."
               + ("" if co.is_verified else " Finish company verification so students can see you."),
               link="/company/profile", kind=Notification.Kind.VERIFICATION, sender=request.user)
    else:
        notify(co.user, "Map claim not approved", f"Your claim for “{place.name}” was not approved. Reason: {notes}",
               link="/map", kind=Notification.Kind.VERIFICATION, sender=request.user)
    return Response(_claim(c))


# ------------------------------------------------------------------ review moderation

def _admin_review(r):
    reports = list(r.reports.select_related("reporter"))
    return {"id": r.id, "rating": r.rating, "title": r.title, "body": r.body, "is_visible": r.is_visible,
            "moderation_note": r.moderation_note, "association_label": r.get_association_display(),
            "created_at": r.created_at, "helpful_count": r.helpful_count,
            "author": r.student.user.get_full_name(), "author_account": r.student.user.email or r.student.user.phone,
            "company": {"name": r.company.name, "slug": r.company.slug},
            "open_reports": sum(1 for x in reports if x.status == "open"),
            "reports": [{"reason": x.get_reason_display(), "details": x.details, "status": x.status,
                         "reporter": str(x.reporter), "created_at": x.created_at} for x in reports]}


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def reviews(request):
    qs = Review.objects.select_related("student__user", "company").order_by("-created_at")
    f = request.query_params.get("filter", "reported")
    if f == "reported":
        qs = qs.filter(reports__status="open").distinct()
    elif f == "hidden":
        qs = qs.filter(is_visible=False)
    if q := (request.query_params.get("q") or "").strip():
        qs = qs.filter(Q(company__name__icontains=q) | Q(title__icontains=q) | Q(body__icontains=q))
    return _paginate(request, qs, _admin_review)


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def review_moderate(request, pk):
    r = get_object_or_404(Review.objects.select_related("student__user", "company"), pk=pk)
    action, note = request.data.get("action"), (request.data.get("note") or "").strip()[:300]
    if action not in ("hide", "restore", "dismiss"):
        raise ValidationError({"action": "Choose hide, restore or dismiss."})
    if action == "hide":
        if not note:
            raise ValidationError({"note": "Give a reason for hiding this review."})
        r.is_visible, r.moderation_note = False, note
        r.reports.filter(status="open").update(status=ReviewReport.Status.UPHELD)
        notify(r.student.user, "Your review was removed",
               f"Your review of {r.company.name} broke our review guidelines: {note}", link="/notifications",
               kind=Notification.Kind.SYSTEM, sender=request.user)
    else:  # restore or dismiss reports: the review stays / comes back
        r.is_visible, r.moderation_note = True, ""
        r.reports.filter(status="open").update(status=ReviewReport.Status.DISMISSED)
    r.save(update_fields=["is_visible", "moderation_note", "updated_at"])
    audit(request, f"admin.review_{action}", r, note=note)
    return Response(_admin_review(r))
