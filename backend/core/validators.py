"""Secure file upload validation: checks real MIME type (libmagic), extension and size."""
import os
import uuid

import magic
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from PIL import Image, UnidentifiedImageError

RESUME_MIME_TYPES = {
    # Documents
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.oasis.opendocument.text": ".odt",
    "text/rtf": ".rtf",
    "text/plain": ".txt",
    # Portfolio slides
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.oasis.opendocument.presentation": ".odp",
}
# Verification documents stay PDF / Word / photo of the certificate.
DOCUMENT_MIME_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "image/jpeg": ".jpg", "image/png": ".png",
}
IMAGE_MIME_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}

# Office files are containers, and libmagic sometimes names only the container. A container type
# is accepted for the extensions that really use it; its contents still decide the stored type.
ZIP_CONTAINERS = {"application/zip", "application/octet-stream", "application/x-zip-compressed"}
OLE_CONTAINERS = {"application/vnd.ms-office", "application/x-ole-storage", "application/CDFV2",
                  "application/octet-stream"}
ZIP_EXTENSIONS = {".docx", ".pptx", ".odt", ".odp"}
OLE_EXTENSIONS = {".doc", ".ppt"}
RTF_ALIASES = {"application/rtf", "text/richtext"}


def _sniff(upload):
    pos = upload.tell() if hasattr(upload, "tell") else 0
    upload.seek(0)
    head = upload.read(8192)
    upload.seek(pos)
    return magic.from_buffer(head, mime=True)


def _check(upload, allowed, max_size, label):
    """Validate size, real content type and extension; return the canonical MIME type."""
    if upload.size > max_size:
        raise ValidationError(f"{label} must be smaller than {max_size // (1024 * 1024)} MB.")
    if not upload.size:
        raise ValidationError(f"{label} is empty.")
    ext = os.path.splitext(upload.name)[1].lower()
    ext = ".jpg" if ext == ".jpeg" else ext
    by_ext = {v: k for k, v in allowed.items()}
    mime = _sniff(upload)
    if mime in RTF_ALIASES:
        mime = "text/rtf"
    if ext in by_ext and ((mime in ZIP_CONTAINERS and ext in ZIP_EXTENSIONS)
                          or (mime in OLE_CONTAINERS and ext in OLE_EXTENSIONS)):
        mime = by_ext[ext]
    if mime not in allowed:
        raise ValidationError(f"Unsupported file type ({mime}). Allowed: "
                              f"{', '.join(sorted(set(allowed.values())))}.")
    if ext != allowed[mime]:
        raise ValidationError("File extension does not match its contents.")
    return mime


def validate_resume(upload):
    return _check(upload, RESUME_MIME_TYPES, settings.MAX_RESUME_SIZE, "Resume")


def validate_document(upload):
    return _check(upload, DOCUMENT_MIME_TYPES, settings.MAX_DOCUMENT_SIZE, "Document")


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
