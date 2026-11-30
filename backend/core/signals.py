from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .audit import audit
from .models import AuditLog


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    audit(request, "auth.login", user)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        audit(request, "auth.logout", user)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    ident = str(credentials.get("username") or credentials.get("email") or credentials.get("login") or "")[:120]
    AuditLog.objects.create(action="auth.login_failed", target_repr=ident,
                            ip_address=request.META.get("REMOTE_ADDR") if request else None)
