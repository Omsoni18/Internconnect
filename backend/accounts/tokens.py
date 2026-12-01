import logging
"""JWT issuing with an httpOnly refresh-token cookie, plus signed email links."""
from urllib.parse import urlencode, urlparse

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.tokens import RefreshToken

EMAIL_SALT = "internconnect.email-verify"


# ------------------------------------------------------------------ JWT + cookie

def set_refresh_cookie(response, refresh):
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        str(refresh),
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=settings.REFRESH_COOKIE_PATH,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )


def clear_refresh_cookie(response):
    response.delete_cookie(settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH,
                           samesite=settings.REFRESH_COOKIE_SAMESITE)


def login_response(user, status=200, extra=None):
    """Build the standard auth response: access token in the body, refresh token in a cookie."""
    from rest_framework.response import Response

    from .serializers import MeSerializer

    refresh = RefreshToken.for_user(user)
    data = {"access": str(refresh.access_token), "user": MeSerializer(user).data}
    if extra:
        data.update(extra)
    response = Response(data, status=status)
    set_refresh_cookie(response, refresh)
    from django.contrib.auth.models import update_last_login

    update_last_login(None, user)
    return response


def check_cookie_request(request):
    """CSRF defence for endpoints authenticated by the refresh cookie.

    Requires the custom X-Requested-With header (cross-site pages cannot send it
    without passing a CORS preflight) and, when present, an allowed Origin.
    """
    if request.headers.get("X-Requested-With") != "XMLHttpRequest":
        raise PermissionDenied("Missing X-Requested-With header.")
    origin = request.headers.get("Origin")
    if origin:
        allowed = set(settings.FRONTEND_ORIGINS) | set(settings.CORS_ALLOWED_ORIGINS)
        host = urlparse(origin).netloc
        if origin not in allowed and host != request.get_host():
            raise PermissionDenied("Origin not allowed.")


# ------------------------------------------------------------------ email links

def frontend_link(path, **params):
    return f"{settings.FRONTEND_URL}{path}?{urlencode(params)}"


def make_email_token(user):
    return signing.dumps({"uid": str(user.pk), "email": user.email}, salt=EMAIL_SALT)


def read_email_token(token):
    return signing.loads(token, salt=EMAIL_SALT, max_age=settings.EMAIL_VERIFICATION_MAX_AGE)


def _send(template, subject, user, context):
    body = render_to_string(f"emails/{template}.txt", {"user": user, **context})
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
    except Exception:  # an email outage must not break sign-up; the user can press "Resend"
        logging.getLogger(__name__).exception("Could not send %s email to user %s", template, user.pk)


def send_verification_email(user):
    link = frontend_link("/verify-email", token=make_email_token(user))
    _send("verify_email", "Verify your InternConnect email", user, {"link": link})


def send_password_reset_email(user):
    link = frontend_link("/reset-password", uid=urlsafe_base64_encode(force_bytes(user.pk)),
                         token=default_token_generator.make_token(user))
    _send("password_reset", "Reset your InternConnect password", user, {"link": link})
