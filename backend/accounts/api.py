"""Authentication & account API.

All sign-in methods end in `login_response()`: a short-lived JWT access token in the
JSON body (kept in memory by the SPA) and a rotating refresh token in an httpOnly cookie.
"""
import logging

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth import password_validation
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.db import transaction
from django.http import JsonResponse
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from core import turnstile
from core.audit import audit, client_ip

from . import serializers as s
from .models import User
from .roles import assign_role
from .services import OTPError, send_otp, verify_otp
from .tokens import (
    check_cookie_request, clear_refresh_cookie, login_response, read_email_token, send_password_reset_email,
    send_verification_email,
)

logger = logging.getLogger(__name__)


class AuthThrottle(SimpleRateThrottle):
    """Per-IP rate limit for unauthenticated auth endpoints (rate: THROTTLE_AUTH)."""

    scope = "auth"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class OTPThrottle(AuthThrottle):
    scope = "otp"


def lockout_response(request, *args, **kwargs):
    """django-axes lockout -> JSON 429."""
    return JsonResponse({"detail": "Too many failed sign-in attempts. Try again in an hour or reset your password."},
                        status=429)


def _recent_failures(email):
    """Failed password attempts recorded by django-axes for this email (any IP)."""
    from axes.models import AccessAttempt
    from django.db.models import Sum
    return AccessAttempt.objects.filter(username=email).aggregate(n=Sum("failures_since_start"))["n"] or 0


def _needs_verification(user):
    return settings.EMAIL_VERIFICATION == "mandatory" and user.email and not user.email_verified


# ------------------------------------------------------------------ config


@api_view(["GET"])
@permission_classes([AllowAny])
def auth_config(request):
    """Public settings the SPA needs to render sign-in options (CDN-cacheable)."""
    return _public_cache(Response({
        "google_client_id": settings.GOOGLE_OAUTH_CLIENT_ID or None,
        "phone_login": settings.PHONE_LOGIN_ENABLED,
        "email_verification": settings.EMAIL_VERIFICATION,
        "turnstile_site_key": settings.TURNSTILE_SITE_KEY if settings.TURNSTILE_SECRET_KEY else None,
    }), 300)


def _public_cache(response, seconds):
    response["Cache-Control"] = f"public, max-age={seconds}"
    return response


# ------------------------------------------------------------------ email & password


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def register(request):
    turnstile.verify(request, "signup")
    ser = s.RegisterSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    d = ser.validated_data
    with transaction.atomic():
        user = User.objects.create_user(email=d["email"], password=d["password"], full_name=d["full_name"])
        assign_role(user, d["role"], d.get("company_name", ""))
    audit(request, "account.signup_email", user, role=user.role)
    if settings.EMAIL_VERIFICATION == "none":
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        return login_response(user, status=201)
    transaction.on_commit(lambda: send_verification_email(user))
    if settings.EMAIL_VERIFICATION == "optional":
        return login_response(user, status=201, extra={"verification_sent": True})
    return Response({"verification_required": True, "email": user.email,
                     "detail": "Check your inbox to verify your email address."}, status=201)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def verify_email(request):
    ser = s.TokenSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    try:
        payload = read_email_token(ser.validated_data["token"])
    except signing.SignatureExpired:
        raise ValidationError({"token": "This link has expired. Request a new verification email."})
    except signing.BadSignature:
        raise ValidationError({"token": "This verification link is invalid."})
    user = User.objects.filter(pk=payload["uid"], email=payload["email"], is_active=True).first()
    if user is None:
        raise ValidationError({"token": "This verification link is invalid."})
    if not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        audit(request, "account.email_verified", user)
    return login_response(user)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def resend_verification(request):
    ser = s.EmailSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    user = User.objects.filter(email__iexact=ser.validated_data["email"], is_active=True).first()
    if user and not user.email_verified:
        transaction.on_commit(lambda: send_verification_email(user))
    return Response({"detail": "If that account needs verification, we've sent a new link."})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def login(request):
    ser = s.LoginSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    email = ser.validated_data["email"].strip().lower()
    if _recent_failures(email) >= settings.TURNSTILE_LOGIN_AFTER_FAILURES:
        turnstile.verify(request, "login")  # bot check only after repeated failed attempts
    user = authenticate(request=request, username=email, password=ser.validated_data["password"])
    if getattr(request, "axes_locked_out", False):
        return lockout_response(request)
    if user is None:
        raise AuthenticationFailed("Incorrect email or password.")
    if _needs_verification(user):
        return Response({"detail": "Please verify your email address first. Check your inbox.",
                         "code": "email_not_verified", "email": user.email}, status=403)
    audit(request, "auth.login", user)
    return login_response(user)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([])  # guarded by the refresh token itself; must not fail on shared campus IPs
def refresh(request):
    """Rotate the refresh cookie and return a new access token."""
    check_cookie_request(request)
    raw = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
    if not raw:
        raise AuthenticationFailed("Not signed in.")
    try:
        old = RefreshToken(raw)
        user = User.objects.get(pk=old["user_id"], is_active=True)
        old.blacklist()
    except (TokenError, User.DoesNotExist, KeyError):
        response = Response({"detail": "Session expired. Please sign in again."}, status=401)
        clear_refresh_cookie(response)
        return response
    return login_response(user)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([])
def logout(request):
    check_cookie_request(request)
    raw = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
    if raw:
        try:
            token = RefreshToken(raw)
            token.blacklist()
        except TokenError:
            pass
    response = Response(status=204)
    clear_refresh_cookie(response)
    return response


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def password_reset(request):
    turnstile.verify(request, "password_reset")
    ser = s.EmailSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    user = User.objects.filter(email__iexact=ser.validated_data["email"], is_active=True).first()
    if user:
        transaction.on_commit(lambda: send_password_reset_email(user))
        audit(request, "account.password_reset_requested", user)
    # Same response either way: don't reveal which emails are registered.
    return Response({"detail": "If an account exists for that email, a reset link is on its way."})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def password_reset_confirm(request):
    ser = s.PasswordResetConfirmSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    d = ser.validated_data
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(d["uid"])), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError, Exception):
        user = None
    if user is None or not default_token_generator.check_token(user, d["token"]):
        raise ValidationError({"token": "This reset link is invalid or has already been used."})
    try:
        password_validation.validate_password(d["password"], user)
    except Exception as exc:
        raise ValidationError({"password": list(exc.messages)})
    user.set_password(d["password"])
    user.email_verified = True  # they proved control of the inbox
    user.save(update_fields=["password", "email_verified"])
    audit(request, "account.password_reset", user)
    return login_response(user)


# ------------------------------------------------------------------ Google


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def google_login(request):
    """Verify a Google Identity Services ID token (signature, audience, issuer, expiry)."""
    if not settings.GOOGLE_OAUTH_CLIENT_ID:
        raise ValidationError({"detail": "Google sign-in is not configured."})
    ser = s.GoogleSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    try:
        info = id_token.verify_oauth2_token(
            ser.validated_data["credential"], google_requests.Request(), settings.GOOGLE_OAUTH_CLIENT_ID
        )
    except ValueError as exc:
        logger.info("Rejected Google token: %s", exc)
        raise AuthenticationFailed("Google sign-in failed. Please try again.")
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise AuthenticationFailed("Invalid token issuer.")
    email = (info.get("email") or "").lower()
    if not email or not info.get("email_verified"):
        raise AuthenticationFailed("Your Google account email is not verified.")
    sub = info["sub"]
    with transaction.atomic():
        user = User.objects.filter(google_sub=sub).first() or User.objects.filter(email__iexact=email).first()
        created = user is None
        if created:
            user = User.objects.create_user(email=email, full_name=(info.get("name") or "")[:150])
        if not user.is_active:
            raise PermissionDenied("This account has been deactivated.")
        user.google_sub = sub
        user.email_verified = True
        if not user.full_name and info.get("name"):
            user.full_name = info["name"][:150]
        user.save()
    audit(request, "account.signup_google" if created else "account.login_google", user)
    return login_response(user, extra={"is_new": created})


# ------------------------------------------------------------------ phone OTP


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([OTPThrottle])
def otp_request(request):
    if not settings.PHONE_LOGIN_ENABLED:
        raise ValidationError({"detail": "Phone sign-in is disabled."})
    turnstile.verify(request, "otp")
    ser = s.PhoneSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    try:
        send_otp(ser.validated_data["phone"], ip=client_ip(request))
    except OTPError as exc:
        raise ValidationError({"phone": str(exc)})
    return Response({"detail": "Code sent.", "phone": ser.validated_data["phone"],
                     "expires_in": settings.OTP_TTL_SECONDS})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([OTPThrottle])
def otp_verify(request):
    ser = s.OTPVerifySerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    phone, code = ser.validated_data["phone"], ser.validated_data["code"]
    try:
        verify_otp(phone, code)
    except OTPError as exc:
        raise ValidationError({"code": str(exc)})
    user = User.objects.filter(phone=phone).first()
    created = user is None
    if created:
        user = User.objects.create_user(phone=phone, phone_verified=True)
    if not user.is_active:
        raise PermissionDenied("This account has been deactivated.")
    if not user.phone_verified:
        user.phone_verified = True
        user.save(update_fields=["phone_verified"])
    audit(request, "account.signup_phone" if created else "account.login_phone", user)
    return login_response(user, extra={"is_new": created})


# ------------------------------------------------------------------ the signed-in user


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me(request):
    if request.method == "PATCH":
        ser = s.SettingsSerializer(request.user, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
    return Response(s.MeSerializer(request.user).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def choose_role(request):
    if request.user.role or request.user.is_staff:
        raise ValidationError({"detail": "Your account type is already set."})
    ser = s.ChooseRoleSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    d = ser.validated_data
    request.user.full_name = d["full_name"]
    request.user.save(update_fields=["full_name"])
    assign_role(request.user, d["role"], d.get("company_name", ""))
    audit(request, "account.role_selected", request.user, role=d["role"])
    return Response(s.MeSerializer(request.user).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_password(request):
    ser = s.PasswordChangeSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    user = request.user
    if user.has_usable_password() and not user.check_password(ser.validated_data.get("current_password") or ""):
        raise ValidationError({"current_password": "Your current password is incorrect."})
    try:
        password_validation.validate_password(ser.validated_data["new_password"], user)
    except Exception as exc:
        raise ValidationError({"new_password": list(exc.messages)})
    user.set_password(ser.validated_data["new_password"])
    user.save(update_fields=["password"])
    audit(request, "account.password_changed", user)
    return Response({"detail": "Password updated."})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([OTPThrottle])
def phone_link_request(request):
    ser = s.PhoneSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    phone = ser.validated_data["phone"]
    if User.objects.filter(phone=phone).exclude(pk=request.user.pk).exists():
        raise ValidationError({"phone": "This number is linked to another account."})
    try:
        send_otp(phone, ip=client_ip(request))
    except OTPError as exc:
        raise ValidationError({"phone": str(exc)})
    return Response({"detail": "Code sent.", "phone": phone})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([OTPThrottle])
def phone_link_verify(request):
    ser = s.OTPVerifySerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    phone = ser.validated_data["phone"]
    if User.objects.filter(phone=phone).exclude(pk=request.user.pk).exists():
        raise ValidationError({"phone": "This number is linked to another account."})
    try:
        verify_otp(phone, ser.validated_data["code"])
    except OTPError as exc:
        raise ValidationError({"code": str(exc)})
    request.user.phone, request.user.phone_verified = phone, True
    request.user.save(update_fields=["phone", "phone_verified"])
    audit(request, "account.phone_linked", request.user)
    return Response(s.MeSerializer(request.user).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def deactivate(request):
    if request.data.get("confirm") != "DELETE":
        raise ValidationError({"confirm": 'Type "DELETE" to confirm.'})
    user = request.user
    user.is_active = False
    user.save(update_fields=["is_active"])
    if user.is_company and hasattr(user, "company_profile"):
        from django.utils import timezone

        from internships.models import Internship

        user.company_profile.internships.filter(status=Internship.Status.PUBLISHED).update(
            status=Internship.Status.CLOSED, closed_at=timezone.now())
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    for t in OutstandingToken.objects.filter(user=user):
        try:
            RefreshToken(t.token).blacklist()
        except TokenError:
            pass
    audit(request, "account.deactivated", user)
    response = Response(status=204)
    clear_refresh_cookie(response)
    return response



def axes_username(request, credentials=None):
    """Username for django-axes: from authenticate() credentials, else the JSON body's email."""
    if credentials and credentials.get("username"):
        return str(credentials["username"]).strip().lower()
    data = getattr(request, "data", None)
    if data is None:
        try:
            import json

            data = json.loads(request.body or b"{}")
        except (ValueError, AttributeError):
            data = {}
    return str(data.get("email") or "").strip().lower() or None
