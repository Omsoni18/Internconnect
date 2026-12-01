"""Secure file upload validation: checks real MIME type (libmagic), extension and size."""
import os
import uuid

import magic
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from PIL import Image, UnidentifiedImageError

RESUME_MIME_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}
DOCUMENT_MIME_TYPES = {**RESUME_MIME_TYPES, "image/jpeg": ".jpg", "image/png": ".png"}
IMAGE_MIME_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def _sniff(upload):
    pos = upload.tell() if hasattr(upload, "tell") else 0
    upload.seek(0)
    head = upload.read(4096)
    upload.seek(pos)
    return magic.from_buffer(head, mime=True)


def _check(upload, allowed, max_size, label):
    if upload.size > max_size:
        raise ValidationError(f"{label} must be smaller than {max_size // (1024 * 1024)} MB.")
    ext = os.path.splitext(upload.name)[1].lower()
    mime = _sniff(upload)
    # DOCX files are zip containers; libmagic may report application/zip.
    if mime in ("application/zip", "application/octet-stream") and ext == ".docx":
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if mime not in allowed:
        raise ValidationError(f"Unsupported file type ({mime}). Allowed: {', '.join(sorted(set(allowed.values())))}.")
    allowed_exts = {allowed[mime]} | ({".jpeg"} if allowed[mime] == ".jpg" else set())
    if ext not in allowed_exts:
        raise ValidationError("File extension does not match its contents.")
    return mime


def validate_resume(upload):
    _check(upload, RESUME_MIME_TYPES, settings.MAX_RESUME_SIZE, "Resume")


def validate_document(upload):
    _check(upload, DOCUMENT_MIME_TYPES, settings.MAX_DOCUMENT_SIZE, "Document")


def validate_image(upload, max_size=None, max_dim=4000):
    _check(upload, IMAGE_MIME_TYPES, max_size or settings.MAX_IMAGE_SIZE, "Image")
    pos = upload.tell()
    try:
        upload.seek(0)
        img = Image.open(upload)
        img.verify()
        if img.width > max_dim or img.height > max_dim:
            raise ValidationError(f"Image dimensions must be at most {max_dim}x{max_dim} pixels.")
    except (UnidentifiedImageError, OSError):
        raise ValidationError("Uploaded file is not a valid image.")
    finally:
        upload.seek(pos)


@deconstructible
class RandomFilename:
    """upload_to callable that discards the user-supplied filename."""

    def __init__(self, prefix):
        self.prefix = prefix

    def __call__(self, instance, filename):
        ext = os.path.splitext(filename)[1].lower()[:6]
        return f"{self.prefix}/{uuid.uuid4().hex}{ext}"


def clean_photo(upload, max_side=2000):
    """Validate an uploaded photo and re-encode it as a fresh JPEG.

    Re-encoding strips EXIF/GPS metadata (privacy), fixes phone rotation, caps the size
    and guarantees the stored bytes are a plain image (no polyglot payloads).
    """
    import io

    from django.core.files.base import ContentFile
    from PIL import ImageOps

    validate_image(upload, max_size=settings.MAX_PHOTO_SIZE, max_dim=10000)
    upload.seek(0)
    img = ImageOps.exif_transpose(Image.open(upload))
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
        img = bg
    img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=85, optimize=True, progressive=True)
    return ContentFile(out.getvalue(), name="photo.jpg")
