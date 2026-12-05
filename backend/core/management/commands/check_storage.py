"""Test the S3/R2 bucket configured in AWS_* before (or after) switching uploads to it.

    python manage.py check_storage

Works while USE_S3 is still off, so the credentials can be verified first. It writes a small
private test object, reads it back, deletes it, and makes sure the object is NOT readable
without a signature (i.e. the bucket is private). The result is saved and shown on
/api/v1/status/data/ ("storage"), so it can be checked without a shell on the server.
"""
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError


def record(ok, note):
    from core.models import DataImport
    DataImport.objects.update_or_create(key="storage-check", defaults={"note": (("OK: " if ok else "FAILED: ") + note)[:255]})


class Command(BaseCommand):
    help = "Check the S3/R2 bucket from the AWS_* settings: write, read, delete, and confirm it is private."

    def handle(self, *args, **opts):
        missing = [k for k in ("AWS_STORAGE_BUCKET_NAME", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_S3_ENDPOINT_URL")
                   if not getattr(settings, k, "")]
        if missing:
            msg = f"not configured ({', '.join(missing)} missing)"
            record(False, msg)
            raise CommandError(f"Storage {msg}.")
        try:
            note = self.run_checks()
        except CommandError as exc:
            record(False, str(exc))
            raise
        except Exception as exc:  # botocore errors carry the useful message (bad key, no bucket...)
            msg = f"{type(exc).__name__}: {exc}"
            record(False, msg)
            raise CommandError(msg)
        record(True, note)
        self.stdout.write(self.style.SUCCESS(note))

    def storage(self):
        from botocore.config import Config
        from storages.backends.s3 import S3Storage
        config = getattr(settings, "AWS_S3_CLIENT_CONFIG", None) or Config(
            signature_version="s3v4", request_checksum_calculation="when_required",
            response_checksum_validation="when_required", connect_timeout=5, read_timeout=30)
        return S3Storage(location="private", default_acl=None, querystring_auth=True, file_overwrite=False,
                         bucket_name=settings.AWS_STORAGE_BUCKET_NAME, access_key=settings.AWS_ACCESS_KEY_ID,
                         secret_key=settings.AWS_SECRET_ACCESS_KEY, endpoint_url=settings.AWS_S3_ENDPOINT_URL,
                         region_name=settings.AWS_S3_REGION_NAME, client_config=config)

    def run_checks(self):
        import urllib.error
        import urllib.request

        st = self.storage()
        name = f"healthcheck/{uuid.uuid4().hex}.txt"
        payload = b"internconnect storage check"
        saved = st.save(name, ContentFile(payload))
        try:
            with st.open(saved, "rb") as fh:
                if fh.read() != payload:
                    raise CommandError("read back different content")
            # The same object without a signature must be refused: the bucket has to be private.
            unsigned = st.url(saved).split("?", 1)[0]
            try:
                with urllib.request.urlopen(unsigned, timeout=10) as r:
                    status = r.status
            except urllib.error.HTTPError as exc:
                status = exc.code
            if status == 200:
                raise CommandError("the bucket is PUBLIC: files can be read without a signed URL. "
                                   "Turn off public access on the bucket (R2 > bucket > Settings).")
        finally:
            st.delete(saved)
        if st.exists(saved):
            raise CommandError("test file could not be deleted (the API token needs Object Read & Write)")
        return (f"bucket {settings.AWS_STORAGE_BUCKET_NAME} is reachable, private, and allows write/read/delete"
                + ("" if settings.USE_S3 else "; set USE_S3=True to start storing uploads there"))
