"""Storage for private uploads (resumes, verification documents).

Files here never get a public URL. They are streamed to authorised users by
permission-checked API views. In production they live under a "private/" prefix
of the (private) S3 bucket; locally under PRIVATE_MEDIA_ROOT.
"""
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.functional import LazyObject


class _PrivateStorage(LazyObject):
    def _setup(self):
        if getattr(settings, "USE_S3", False):
            from storages.backends.s3 import S3Storage

            self._wrapped = S3Storage(location="private", default_acl=None, querystring_auth=True)
        else:
            self._wrapped = FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


private_storage = _PrivateStorage()


def get_private_storage():
    return private_storage
