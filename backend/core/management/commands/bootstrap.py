"""Start-up tasks for hosts without a shell (e.g. Render's free plan).

Driven by environment variables, safe to run on every start:
- ADMIN_EMAIL + ADMIN_PASSWORD: create that platform admin if it doesn't exist yet
  (an existing account is never changed - remove the variables after the first deploy).
- Always: close internships/jobs whose deadline has passed (replaces the daily cron job).
"""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
import os


class Command(BaseCommand):
    help = "Idempotent start-up tasks configured by environment variables."

    def handle(self, *args, **opts):
        User = get_user_model()
        email = (os.environ.get("ADMIN_EMAIL") or "").strip().lower()
        password = os.environ.get("ADMIN_PASSWORD") or ""
        if email and password:
            if User.objects.filter(email__iexact=email).exists():
                self.stdout.write("bootstrap: admin account already exists - leaving it unchanged.")
            else:
                try:
                    validate_password(password)
                except ValidationError as exc:
                    self.stderr.write(f"bootstrap: ADMIN_PASSWORD is too weak: {' '.join(exc.messages)}")
                else:
                    User.objects.create_superuser(email=email, password=password)
                    self.stdout.write(self.style.SUCCESS(f"bootstrap: created admin {email}. Remove ADMIN_PASSWORD now."))
        try:
            call_command("close_expired_internships")
        except Exception as exc:  # never block start-up
            self.stderr.write(f"bootstrap: close_expired_internships failed: {exc}")
