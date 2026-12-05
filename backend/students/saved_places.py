"""Saved places for the map: favourite companies, lists with notes (shareable by link) and saved routes.

Everything is stored per student account, so it syncs across devices. Only the owner can read or
change their items; a shared list is readable (not editable) by anyone with its link until the
owner stops sharing it.
"""
import secrets

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from companies.models import CompanyProfile
from core.media import media_url
from core.permissions import IsStudent
from internships.models import Internship

from .models import FavouriteCompany, SavedList, SavedListItem, SavedRoute

MAX_LISTS = 30
MAX_ITEMS = 200
MAX_ROUTES = 50
MAX_FAVOURITES = 300


def _student(request):
    return request.user.student_profile


def _in_india(lat, lng):
    return lat is not None and lng is not None and 6.0 <= float(lat) <= 37.6 and 68.0 <= float(lng) <= 97.5


def _company_card(c, request=None):
    return {"id": str(c.pk), "name": c.name, "slug": c.slug, "logo": media_url(c.logo),
            "city_name": c.city.name if c.city_id else "", "is_verified": c.is_verified,
            "location": ({"lat": float(c.latitude), "lng": float(c.longitude)} if c.latitude is not None else
                         {"lat": float(c.city.latitude), "lng": float(c.city.longitude)} if c.city_id else None)}


def _public_company(qs):
    return qs.filter(is_verified=True, is_suspended=False)


# ------------------------------------------------------------------ favourite companies

@api_view(["GET", "POST"])
@permission_classes([IsStudent])
def favourites(request):
    student = _student(request)
    if request.method == "POST":
        company = get_object_or_404(_public_company(CompanyProfile.objects.all()), slug=request.data.get("company"))
        if student.favourite_companies.count() >= MAX_FAVOURITES:
            return Response({"detail": f"You can save up to {MAX_FAVOURITES} companies."}, status=400)
        fav, created = FavouriteCompany.objects.get_or_create(
            student=student, company=company, defaults={"note": str(request.data.get("note", ""))[:500]})
        return Response({"company": company.slug, "note": fav.note}, status=201 if created else 200)
    rows = [{"company": _company_card(f.company, request), "note": f.note, "saved_at": f.created_at}
            for f in student.favourite_companies.select_related("company__city")]
    return Response({"results": rows, "slugs": [r["company"]["slug"] for r in rows]})


@api_view(["PATCH", "DELETE"])
@permission_classes([IsStudent])
def favourite_detail(request, slug):
    fav = get_object_or_404(FavouriteCompany, student=_student(request), company__slug=slug)
    if request.method == "DELETE":
        fav.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    fav.note = str(request.data.get("note", ""))[:500]
    fav.save(update_fields=["note", "updated_at"])
    return Response({"company": slug, "note": fav.note})


# ------------------------------------------------------------------ lists

class ListSerializer(serializers.ModelSerializer):
    item_count = serializers.IntegerField(source="items.count", read_only=True)
    shared = serializers.SerializerMethodField()

    class Meta:
        model = SavedList
        fields = ["id", "name", "description", "item_count", "shared", "share_token", "updated_at"]
        read_only_fields = ["share_token", "updated_at"]

    def get_shared(self, obj):
        return bool(obj.share_token)


def _item_row(i, request):
    row = {"id": i.pk, "kind": i.kind, "note": i.note, "added_at": i.created_at}
    if i.kind == "company":
        row["company"] = _company_card(i.company, request)
        row["title"] = i.company.name
    elif i.kind == "opportunity":
        o = i.internship
        row["opportunity"] = {"id": str(o.pk), "slug": o.slug, "title": o.title, "kind": o.kind,
                              "company": o.company.name, "is_live": o.is_live}
        row["title"] = o.title
    else:
        row["title"] = i.label
        row["location"] = {"lat": float(i.latitude), "lng": float(i.longitude)}
    return row


def _list_detail(lst, request, owner=True):
    data = ListSerializer(lst).data
    if not owner:
        data.pop("share_token")
    items = lst.items.select_related("company__city", "internship__company")
    if not owner:  # never expose things that aren't public any more
        items = [i for i in items if i.kind == "place"
                 or (i.kind == "company" and i.company.is_verified and not i.company.is_suspended)
                 or (i.kind == "opportunity" and i.internship.is_live)]
    data["items"] = [_item_row(i, request) for i in items]
    return data


@api_view(["GET", "POST"])
@permission_classes([IsStudent])
def lists(request):
    student = _student(request)
    if request.method == "POST":
        if student.saved_lists.count() >= MAX_LISTS:
            return Response({"detail": f"You can have up to {MAX_LISTS} lists."}, status=400)
        s = ListSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                lst = s.save(student=student)
        except IntegrityError:
            return Response({"name": ["You already have a list with this name."]}, status=400)
        return Response(ListSerializer(lst).data, status=201)
    return Response({"results": ListSerializer(student.saved_lists.prefetch_related("items"), many=True).data})


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsStudent])
def list_detail(request, pk):
    lst = get_object_or_404(SavedList, pk=pk, student=_student(request))
    if request.method == "DELETE":
        lst.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    if request.method == "PATCH":
        s = ListSerializer(lst, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        if "share" in request.data:  # turn the read-only share link on or off
            lst.share_token = secrets.token_urlsafe(16)[:22] if request.data["share"] in (True, "true", "1") else None
        try:
            with transaction.atomic():
                s.save(share_token=lst.share_token)
        except IntegrityError:
            return Response({"name": ["You already have a list with this name."]}, status=400)
    return Response(_list_detail(lst, request))


@api_view(["POST"])
@permission_classes([IsStudent])
def list_items(request, pk):
    lst = get_object_or_404(SavedList, pk=pk, student=_student(request))
    if lst.items.count() >= MAX_ITEMS:
        return Response({"detail": f"A list can hold up to {MAX_ITEMS} items."}, status=400)
    kind, d = request.data.get("kind"), request.data
    item = SavedListItem(saved_list=lst, kind=kind, note=str(d.get("note", ""))[:500])
    if kind == "company":
        item.company = get_object_or_404(_public_company(CompanyProfile.objects.all()), slug=d.get("company"))
        dup = lst.items.filter(kind=kind, company=item.company)
    elif kind == "opportunity":
        item.internship = get_object_or_404(Internship.objects.filter(status="published"), slug=d.get("opportunity"))
        dup = lst.items.filter(kind=kind, internship=item.internship)
    elif kind == "place":
        try:
            item.latitude, item.longitude = round(float(d.get("lat")), 6), round(float(d.get("lng")), 6)
        except (TypeError, ValueError):
            return Response({"lat": ["Give lat and lng."]}, status=400)
        if not _in_india(item.latitude, item.longitude):
            return Response({"lat": ["Only places in India can be saved."]}, status=400)
        item.label = str(d.get("label", "")).strip()[:200]
        if not item.label:
            return Response({"label": ["Give the place a name."]}, status=400)
        dup = lst.items.filter(kind=kind, latitude=item.latitude, longitude=item.longitude)
    else:
        return Response({"kind": ["Use company, opportunity or place."]}, status=400)
    if dup.exists():
        return Response({"detail": "Already in this list."}, status=200)
    item.save()
    lst.save(update_fields=["updated_at"])
    return Response(_item_row(item, request), status=201)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsStudent])
def list_item_detail(request, pk, item_id):
    item = get_object_or_404(SavedListItem, pk=item_id, saved_list__pk=pk, saved_list__student=_student(request))
    if request.method == "DELETE":
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    item.note = str(request.data.get("note", ""))[:500]
    item.save(update_fields=["note", "updated_at"])
    return Response(_item_row(item, request))


@api_view(["GET"])
@permission_classes([AllowAny])
def shared_list(request, token):
    lst = get_object_or_404(SavedList.objects.select_related("student__user"), share_token=token)
    data = _list_detail(lst, request, owner=False)
    data["owner"] = (lst.student.user.get_full_name() or "A student").split(" ")[0]  # first name only
    return Response(data)


# ------------------------------------------------------------------ saved routes

class RouteSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedRoute
        fields = ["id", "name", "from_label", "from_lat", "from_lng", "to_label", "to_lat", "to_lng", "mode", "target", "created_at"]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        for end in ("from", "to"):
            if not _in_india(attrs.get(f"{end}_lat"), attrs.get(f"{end}_lng")):
                raise serializers.ValidationError({f"{end}_lat": "Only places in India are supported."})
        return attrs


@api_view(["GET", "POST"])
@permission_classes([IsStudent])
def routes(request):
    student = _student(request)
    if request.method == "POST":
        if student.saved_routes.count() >= MAX_ROUTES:
            return Response({"detail": f"You can save up to {MAX_ROUTES} routes."}, status=400)
        s = RouteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(RouteSerializer(s.save(student=student)).data, status=201)
    return Response({"results": RouteSerializer(student.saved_routes.all(), many=True).data})


@api_view(["DELETE"])
@permission_classes([IsStudent])
def route_detail(request, pk):
    get_object_or_404(SavedRoute, pk=pk, student=_student(request)).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
