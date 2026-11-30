"""Phone OTP issuing/verification with rate limiting."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import PhoneOTP
from .sms import SMSDeliveryError, get_sms_backend


class OTPError(Exception):
    pass


def normalize_phone(raw):
    """Accepts 10-digit Indian numbers or full E.164 numbers; returns E.164."""
    digits = "".join(ch for ch in raw if ch.isdigit() or ch == "+")
    if digits.startswith("+"):
        return digits
    digits = digits.lstrip("0")
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return "+" + digits


def send_otp(phone, ip=None):
    now = timezone.now()
    recent = PhoneOTP.objects.filter(phone=phone, created_at__gte=now - timedelta(hours=1))
    if recent.count() >= settings.OTP_SEND_LIMIT_PER_HOUR:
        raise OTPError("Too many codes requested for this number. Please try again in an hour.")
    if ip and PhoneOTP.objects.filter(ip_address=ip, created_at__gte=now - timedelta(hours=1)).count() >= 20:
        raise OTPError("Too many requests from your network. Please try again later.")
    last = recent.order_by("-created_at").first()
    if last and (now - last.created_at).total_seconds() < settings.OTP_RESEND_COOLDOWN_SECONDS:
        wait = settings.OTP_RESEND_COOLDOWN_SECONDS - int((now - last.created_at).total_seconds())
        raise OTPError(f"Please wait {wait} seconds before requesting another code.")
    otp, code = PhoneOTP.issue(phone, ip=ip)
    try:
        get_sms_backend().send_otp(phone, code)
    except SMSDeliveryError as exc:
        otp.consumed_at = timezone.now()
        otp.save(update_fields=["consumed_at"])
        raise OTPError(str(exc))
    return otp


def verify_otp(phone, code):
    otp = PhoneOTP.objects.filter(phone=phone, consumed_at__isnull=True).order_by("-created_at").first()
    if otp is None or not otp.is_usable:
        raise OTPError("This code has expired. Please request a new one.")
    if not otp.verify(code):
        left = settings.OTP_MAX_ATTEMPTS - otp.attempts
        if left <= 0:
            raise OTPError("Too many wrong attempts. Please request a new code.")
        raise OTPError(f"Incorrect code. {left} attempt(s) left.")
    return True
