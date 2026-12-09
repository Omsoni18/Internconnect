"""
Database-backed internship search used by both the HTML pages and the REST API.

- Full-text search: PostgreSQL tsvector (weighted, GIN-indexed) with prefix matching,
  plus a trigram-free icontains fallback on title/company for very short terms.
- Distance: PostGIS geography distance (GiST-indexed) to the listing's branch office or city.
"""
import re
from datetime import timedelta

from django import forms
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import Case, Exists, F, FloatField, OuterRef, Q, Value, When
from django.utils import timezone

from core.models import City

from .models import Category, Internship

SORT_CHOICES = [
    ("relevance", "Most relevant"),
    ("latest", "Latest"),
    ("stipend", "Highest stipend"),
    ("distance", "Nearest"),
    ("deadline", "Closing soon"),
]
DURATION_CHOICES = [("", "Any duration"), ("1", "Up to 1 month"), ("2", "Up to 2 months"), ("3", "Up to 3 months"),
                    ("6", "Up to 6 months"), ("12", "Up to 12 months")]
DISTANCE_CHOICES = [("", "Any distance"), ("5", "Within 5 km"), ("10", "Within 10 km"), ("25", "Within 25 km"),
                    ("50", "Within 50 km"), ("100", "Within 100 km"), ("250", "Within 250 km")]
DEADLINE_CHOICES = [("", "Any deadline"), ("3", "Closing in 3 days"), ("7", "Closing in 7 days"),
                    ("15", "Closing in 15 days"), ("30", "Closing in 30 days")]
PAID_CHOICES = [("", "Paid & unpaid"), ("paid", "Paid only"), ("unpaid", "Unpaid only")]
SALARY_CHOICES = [("", "Any salary"), ("200000", "₹2 LPA+"), ("300000", "₹3 LPA+"), ("500000", "₹5 LPA+"),
                  ("800000", "₹8 LPA+"), ("1200000", "₹12 LPA+"), ("2000000", "₹20 LPA+")]
STIPEND_CHOICES = [("", "Any stipend"), ("2000", "₹2,000+"), ("5000", "₹5,000+"), ("10000", "₹10,000+"),
                   ("15000", "₹15,000+"), ("25000", "₹25,000+"), ("40000", "₹40,000+")]


class InternshipSearchForm(forms.Form):
    q = forms.CharField(required=False, max_length=120, label="Title, skill or keyword")
    kind = forms.ChoiceField(choices=[("", "Internships & jobs")] + Internship.Kind.choices, required=False)
    salary_min = forms.TypedChoiceField(choices=SALARY_CHOICES, required=False, coerce=int, empty_value=None)
    category = forms.ModelChoiceField(
        queryset=Category.objects.filter(is_active=True), required=False, to_field_name="slug",
        empty_label="All academic fields", label="Academic field",
    )
    company = forms.CharField(required=False, max_length=120)
    location = forms.CharField(required=False, max_length=100, help_text="City, state or 'remote'")
    skills = forms.CharField(required=False, max_length=200, help_text="Comma separated")
    internship_type = forms.ChoiceField(choices=[("", "Full or part-time")] + Internship.Type.choices, required=False)
    duration = forms.TypedChoiceField(choices=DURATION_CHOICES, required=False, coerce=int, empty_value=None)
    city = forms.ModelChoiceField(queryset=City.objects.all(), required=False, empty_label="Any city")
    state = forms.ChoiceField(required=False)
    distance = forms.TypedChoiceField(choices=DISTANCE_CHOICES, required=False, coerce=int, empty_value=None)
    near = forms.ModelChoiceField(
        queryset=City.objects.all(), required=False, empty_label="Choose a city", label="Distance from"
    )
    district = forms.CharField(required=False, max_length=100)
    area = forms.IntegerField(required=False, min_value=1, help_text="Administrative area id (map borders)")
    near_point = forms.CharField(required=False, max_length=40, help_text="lat,lng - distance from an exact spot")
    paid = forms.ChoiceField(choices=PAID_CHOICES, required=False, label="Paid / unpaid")
    stipend_min = forms.TypedChoiceField(choices=STIPEND_CHOICES, required=False, coerce=int, empty_value=None,
                                         label="Minimum stipend")
    work_mode = forms.MultipleChoiceField(choices=Internship.WorkMode.choices, required=False,
                                          widget=forms.CheckboxSelectMultiple)
    qualification = forms.ChoiceField(choices=[("", "Any qualification")] + Internship.Qualification.choices[1:],
                                      required=False)
    experience = forms.ChoiceField(choices=[("", "Any experience")] + Internship.Experience.choices, required=False)
    deadline_within = forms.TypedChoiceField(choices=DEADLINE_CHOICES, required=False, coerce=int, empty_value=None,
                                             label="Application deadline")
    sort = forms.ChoiceField(choices=SORT_CHOICES, required=False)

    def __init__(self, *args, default_near=None, **kwargs):
        super().__init__(*args, **kwargs)
        from core.places import states as all_states
        states = all_states()
        self.fields["state"].choices = [("", "Any state")] + [(s, s) for s in states]
        self.default_near = default_near

    def clean_near_point(self):
        raw = self.cleaned_data.get("near_point")
        if not raw:
            return None
        from core.spatial import parse_point
        try:
            return parse_point(raw, "near_point")
        except ValueError:
            raise forms.ValidationError("Use lat,lng inside India.")

    def clean(self):
        data = super().clean()
        if data.get("near_point"):
            data["near"] = data["near_point"]
            return data
        if (data.get("distance") or data.get("sort") == "distance") and not (data.get("near") or self.default_near):
            data["near"] = data.get("city")
        if not data.get("near"):
            data["near"] = self.default_near
        return data


_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)


def build_tsquery(text):
    """Turn user input into a safe prefix tsquery: 'data anal' -> 'data:* & anal:*'."""
    tokens = [t for t in _TOKEN_RE.findall(text.lower()) if t][:8]
    if not tokens:
        return None
    return SearchQuery(" & ".join(f"{t}:*" for t in tokens), search_type="raw", config="english")


# Listing in the company's own (pinned) headquarters city -> measure to the headquarters pin.
_AT_HQ = Q(city__isnull=False, company__latitude__isnull=False, city=F("company__city"))


def distance_expression(origin):
    """PostGIS distance in km from ``origin`` (a City or a (lat, lng) tuple) to the listing's office.

    The office is the listing's branch when it has one, else the company's pinned headquarters
    when the listing is in the headquarters' city, else the listing's city centre. Remote listings
    without a city get NULL.
    """
    from core.spatial import DistanceKm, field_point, point
    lat, lng = (float(origin.latitude), float(origin.longitude)) if hasattr(origin, "latitude") else origin
    o = point(lat, lng)
    return Case(
        When(branch__isnull=False, then=DistanceKm(field_point("branch__"), o)),
        When(_AT_HQ, then=DistanceKm(field_point("company__"), o)),
        When(city__isnull=False, then=DistanceKm(field_point("city__"), o)),
        default=Value(None, output_field=FloatField()), output_field=FloatField())


def within_expression(origin, km):
    """Index-assisted radius filter matching distance_expression()."""
    from core.spatial import DWithin, field_point, point
    lat, lng = (float(origin.latitude), float(origin.longitude)) if hasattr(origin, "latitude") else origin
    o = point(lat, lng)
    return ((Q(branch__isnull=False) & Q(DWithin(field_point("branch__"), o, km)))
            | (Q(branch__isnull=True) & _AT_HQ & Q(DWithin(field_point("company__"), o, km)))
            | (Q(branch__isnull=True, city__isnull=False) & ~_AT_HQ & Q(DWithin(field_point("city__"), o, km))))


def in_area_expression(area_id):
    """Listings whose office (as in distance_expression) lies inside an administrative area's border."""
    from core.spatial import InArea, field_point
    return ((Q(branch__isnull=False) & Q(InArea(field_point("branch__"), area_id)))
            | (Q(branch__isnull=True) & _AT_HQ & Q(InArea(field_point("company__"), area_id)))
            | (Q(branch__isnull=True, city__isnull=False) & ~_AT_HQ & Q(InArea(field_point("city__"), area_id))))


def search_internships(params, base_qs=None):
    """Apply cleaned search params (dict) to the live internship queryset."""
    qs = (base_qs if base_qs is not None else Internship.objects.live()).select_related(
        "company", "category", "city", "branch"
    ).prefetch_related("skills")
    p = params
    q = (p.get("q") or "").strip()
    sort = p.get("sort") or ("relevance" if q else "latest")

    if q:
        tsq = build_tsquery(q)
        cond = Q(title__icontains=q) | Q(company__name__icontains=q)
        if tsq is not None:
            cond |= Q(search_vector=tsq)
            qs = qs.annotate(rank=SearchRank(F("search_vector"), tsq))
        qs = qs.filter(cond)
    if p.get("kind"):
        qs = qs.filter(kind=p["kind"])
    if p.get("salary_min"):
        qs = qs.filter(kind=Internship.Kind.JOB, salary_max__gte=p["salary_min"])
    if p.get("category"):
        qs = qs.filter(category=p["category"])
    if p.get("company"):
        qs = qs.filter(company__name__icontains=p["company"].strip())
    if p.get("location"):
        loc = p["location"].strip()
        if loc.lower() in ("remote", "work from home", "wfh"):
            qs = qs.filter(work_mode=Internship.WorkMode.REMOTE)
        else:
            qs = qs.filter(Q(city__name__icontains=loc) | Q(city__district__icontains=loc) | Q(city__state__icontains=loc))
    if p.get("skills"):
        names = [s.strip() for s in p["skills"].split(",") if s.strip()][:10]
        if names:
            skill_q = Q()
            for n in names:
                skill_q |= Q(skill__name__icontains=n)
            through = Internship.skills.through.objects.filter(skill_q, internship_id=OuterRef("pk"))
            qs = qs.filter(Exists(through))
    if p.get("internship_type"):
        qs = qs.filter(internship_type=p["internship_type"])
    if p.get("duration"):
        qs = qs.filter(duration_months__lte=p["duration"])
    if p.get("city"):
        qs = qs.filter(city=p["city"])
    if p.get("state"):
        qs = qs.filter(city__state=p["state"])
    if p.get("district"):
        qs = qs.filter(city__district__iexact=p["district"])
    if p.get("area"):
        qs = qs.filter(in_area_expression(p["area"]))
    if p.get("paid") == "paid":
        qs = qs.filter(is_paid=True)
    elif p.get("paid") == "unpaid":
        qs = qs.filter(is_paid=False)
    if p.get("stipend_min"):
        qs = qs.filter(is_paid=True, stipend_max__gte=p["stipend_min"])
    if p.get("work_mode"):
        qs = qs.filter(work_mode__in=p["work_mode"])
    if p.get("qualification"):
        qs = qs.filter(qualification__in=[p["qualification"], Internship.Qualification.ANY])
    if p.get("experience"):
        qs = qs.filter(experience=p["experience"])
    if p.get("deadline_within"):
        qs = qs.filter(deadline__lte=timezone.localdate() + timedelta(days=p["deadline_within"]))

    near = p.get("near")
    if near is not None:
        qs = qs.annotate(distance_km=distance_expression(near))
        if p.get("distance"):
            qs = qs.filter(within_expression(near, p["distance"]))

    if sort == "relevance" and q:
        qs = qs.order_by(F("rank").desc(nulls_last=True), "-published_at")
    elif sort == "stipend":
        qs = qs.order_by("-salary_max", "-is_paid", "-stipend_max", "-published_at")
    elif sort == "distance" and near is not None:
        qs = qs.order_by(F("distance_km").asc(nulls_last=True), "-published_at")
    elif sort == "deadline":
        qs = qs.order_by("deadline", "-published_at")
    else:
        qs = qs.order_by("-published_at", "-created_at")
    return qs


def recommended_for(student, limit=6):
    """Simple preference-based recommendations for the student dashboard."""
    qs = Internship.objects.live().select_related("company", "category", "city", "branch")
    cats = list(student.preferred_categories.values_list("pk", flat=True))
    skills = list(student.skills.values_list("pk", flat=True))
    cond = Q()
    if cats:
        cond |= Q(category_id__in=cats)
    if skills:
        cond |= Q(skills__in=skills)
    if cond:
        qs = qs.filter(cond)
    if student.paid_preference == "paid":
        qs = qs.filter(is_paid=True)
    if student.preferred_work_modes:
        qs = qs.filter(work_mode__in=student.preferred_work_modes)
    applied = student.applications.values("internship_id")
    qs = qs.exclude(pk__in=applied)
    city = student.preferred_city or student.city
    if city:
        qs = qs.annotate(distance_km=distance_expression(city)).order_by(
            F("distance_km").asc(nulls_last=True), "-published_at"
        )
    else:
        qs = qs.order_by("-published_at")
    return list(qs.distinct()[:limit]) if not city else _dedupe(qs[: limit * 3], limit)


def _dedupe(qs, limit):
    seen, out = set(), []
    for item in qs:
        if item.pk not in seen:
            seen.add(item.pk)
            out.append(item)
        if len(out) == limit:
            break
    return out
