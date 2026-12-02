from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, parser_classes, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from applications.models import Application
from core.audit import audit
from core.permissions import IsStudent, has_role
from core.validators import validate_image, validate_resume
from internships.models import SavedInternship
from internships.search import recommended_for
from internships.serializers import InternshipCardSerializer
from interviews.models import Interview

from . import serializers as s
from .models import Certification, Education, Experience, Project, Resume


def _profile(request):
    return request.user.student_profile


@api_view(["GET", "PATCH"])
@permission_classes([IsStudent])
def profile(request):
    sp = _profile(request)
    if request.method == "PATCH":
        ser = s.StudentProfileSerializer(sp, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        sp.refresh_from_db()
    return Response(s.StudentProfileSerializer(sp).data)


@api_view(["POST", "DELETE"])
@permission_classes([IsStudent])
@parser_classes([MultiPartParser, FormParser])
def profile_photo(request):
    sp = _profile(request)
    if request.method == "DELETE":
        sp.photo.delete(save=True)
        return Response(s.StudentProfileSerializer(sp).data)
    upload = request.FILES.get("photo")
    if not upload:
        raise ValidationError({"photo": "Choose an image."})
    try:
        validate_image(upload)
    except DjangoValidationError as exc:
        raise ValidationError({"photo": exc.messages})
    if sp.photo:
        sp.photo.delete(save=False)
    sp.photo = upload
    sp.save(update_fields=["photo", "updated_at"])
    return Response(s.StudentProfileSerializer(sp).data)


class _SectionViewSet(viewsets.ModelViewSet):
    permission_classes = [IsStudent]
    model = None
    http_method_names = ["get", "post", "patch", "delete"]
    pagination_class = None

    def get_queryset(self):
        return self.model.objects.filter(student=_profile(self.request))

    def perform_create(self, serializer):
        serializer.save(student=_profile(self.request))


class EducationViewSet(_SectionViewSet):
    model, serializer_class = Education, s.EducationSerializer


class ExperienceViewSet(_SectionViewSet):
    model, serializer_class = Experience, s.ExperienceSerializer


class ProjectViewSet(_SectionViewSet):
    model, serializer_class = Project, s.ProjectSerializer


class CertificationViewSet(_SectionViewSet):
    model, serializer_class = Certification, s.CertificationSerializer


class ResumeViewSet(viewsets.ModelViewSet):
    permission_classes = [IsStudent]
    serializer_class = s.ResumeSerializer
    http_method_names = ["get", "post", "delete"]
    pagination_class = None
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return Resume.objects.filter(student=_profile(self.request))

    def create(self, request, *args, **kwargs):
        student = _profile(request)
        if student.resumes.count() >= 5:
            raise ValidationError({"detail": "You can keep up to 5 resumes. Delete one to upload another."})
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        upload = ser.validated_data["file"]
        try:
            validate_resume(upload)
        except DjangoValidationError as exc:
            raise ValidationError({"file": exc.messages})
        make_default = ser.validated_data.get("is_default") or not student.resumes.exists()
        resume = ser.save(student=student, original_filename=upload.name[:255], size=upload.size,
                          content_type=getattr(upload, "content_type", "") or "application/octet-stream",
                          is_default=False)
        if make_default:
            resume.make_default()
        audit(request, "resume.uploaded", resume)
        return Response(self.get_serializer(resume).data, status=201)

    def destroy(self, request, *args, **kwargs):
        resume = self.get_object()
        if resume.applications.exists():
            raise ValidationError({"detail": "This resume is attached to applications and can't be deleted."})
        was_default = resume.is_default
        resume.file.delete(save=False)
        resume.delete()
        if was_default and (nxt := _profile(request).resumes.first()):
            nxt.make_default()
        return Response(status=204)

    @action(detail=True, methods=["post"])
    def default(self, request, pk=None):
        resume = self.get_object()
        resume.make_default()
        return Response(self.get_serializer(resume).data)


def can_access_resume(user, resume):
    if not user.is_authenticated or not user.is_active:
        return False
    if has_role(user, "admin"):
        return True
    if user.is_student:
        return resume.student.user_id == user.pk
    if user.is_company:
        return Application.objects.filter(student=resume.student, internship__company__user=user).exclude(
            status=Application.Status.WITHDRAWN).exists()
    return False


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def resume_download(request, pk):
    """Stream a private resume to an authorised user (owner, applied-to company, admin)."""
    resume = get_object_or_404(Resume.objects.select_related("student"), pk=pk)
    if not can_access_resume(request.user, resume):
        raise PermissionDenied("You don't have access to this resume.")
    if request.user.is_company:
        audit(request, "resume.downloaded", resume)
    try:
        fh = resume.file.open("rb")
    except FileNotFoundError:
        raise Http404("File missing")
    inline = request.query_params.get("inline") == "1" and resume.content_type == "application/pdf"
    response = FileResponse(fh, as_attachment=not inline, filename=resume.original_filename,
                            content_type=resume.content_type)
    response["Cache-Control"] = "private, no-store"
    return response


@api_view(["GET"])
@permission_classes([IsStudent])
def dashboard(request):
    student = _profile(request)
    apps = student.applications.select_related("internship__company")
    counts = {st: 0 for st in Application.Status.values}
    for st in apps.values_list("status", flat=True):
        counts[st] += 1
    upcoming = (Interview.objects.filter(
        application__student=student, status__in=["scheduled", "reschedule"],
        scheduled_at__gte=timezone.now() - timedelta(hours=2),
    ).select_related("application__internship__company").order_by("scheduled_at")[:5])
    from applications.serializers import StudentApplicationSerializer
    from interviews.serializers import InterviewSerializer

    rec = recommended_for(student)
    saved = set(student.saved.values_list("internship_id", flat=True))
    rec_data = InternshipCardSerializer(rec, many=True).data
    for row, obj in zip(rec_data, rec):
        row["saved"] = obj.pk in saved
    return Response({
        "completion": student.completion,
        "counts": counts,
        "active": sum(counts[x] for x in Application.ACTIVE_STATUSES),
        "saved_count": len(saved),
        "recent_applications": StudentApplicationSerializer(apps[:5], many=True).data,
        "upcoming_interviews": InterviewSerializer(upcoming, many=True).data,
        "recommended": rec_data,
    })


@api_view(["GET"])
@permission_classes([IsStudent])
def saved(request):
    from core.pagination import StandardPagination

    student = _profile(request)
    qs = SavedInternship.objects.filter(student=student).select_related(
        "internship__company", "internship__city", "internship__category", "internship__branch")
    if request.query_params.get("kind") in ("internship", "job"):
        qs = qs.filter(internship__kind=request.query_params["kind"])
    paginator = StandardPagination()
    page = paginator.paginate_queryset(qs, request)
    applied = set(student.applications.values_list("internship_id", flat=True))
    rows = []
    for item in page:
        row = InternshipCardSerializer(item.internship).data
        row.update({"saved": True, "is_live": item.internship.is_live, "applied": item.internship_id in applied,
                    "saved_at": item.created_at})
        rows.append(row)
    return paginator.get_paginated_response(rows)
