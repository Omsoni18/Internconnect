"""
Pluggable SMS delivery for phone OTP.

Select a provider with the SMS_BACKEND environment variable:
  accounts.sms.TwilioSMSBackend   (Twilio Programmable Messaging)
  accounts.sms.MSG91SMSBackend    (MSG91 OTP API - DLT-compliant for India)
  accounts.sms.ConsoleSMSBackend  (DEVELOPMENT ONLY - prints the real OTP to the server log;
                                   refuses to load when DEBUG=False)

The OTP itself is always generated, hashed, rate-limited and verified for real;
the backend only decides how the code is delivered.
"""
import logging

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


class SMSDeliveryError(Exception):
    pass


class BaseSMSBackend:
    def send_otp(self, phone: str, code: str) -> None:
        raise NotImplementedError

    @staticmethod
    def message(code):
        minutes = settings.OTP_TTL_SECONDS // 60
        return f"{code} is your InternConnect verification code. It expires in {minutes} minutes. Do not share it with anyone."


class TwilioSMSBackend(BaseSMSBackend):
    def __init__(self):
        if not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN):
            raise ImproperlyConfigured("TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN must be set.")
        if not (settings.TWILIO_FROM_NUMBER or settings.TWILIO_MESSAGING_SERVICE_SID):
            raise ImproperlyConfigured("Set TWILIO_FROM_NUMBER or TWILIO_MESSAGING_SERVICE_SID.")
        from twilio.rest import Client

        self.client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

    def send_otp(self, phone, code):
        from twilio.base.exceptions import TwilioRestException

        kwargs = {"to": phone, "body": self.message(code)}
        if settings.TWILIO_MESSAGING_SERVICE_SID:
            kwargs["messaging_service_sid"] = settings.TWILIO_MESSAGING_SERVICE_SID
        else:
            kwargs["from_"] = settings.TWILIO_FROM_NUMBER
        try:
            self.client.messages.create(**kwargs)
        except TwilioRestException as exc:
            logger.warning("Twilio delivery failed: %s", exc)
            raise SMSDeliveryError("Could not send SMS. Please check the number and try again.") from exc


class MSG91SMSBackend(BaseSMSBackend):
    """Uses MSG91's OTP endpoint with our own generated code (template must contain ##OTP##)."""

    URL = "https://control.msg91.com/api/v5/otp"

    def __init__(self):
        if not (settings.MSG91_AUTH_KEY and settings.MSG91_TEMPLATE_ID):
            raise ImproperlyConfigured("MSG91_AUTH_KEY and MSG91_TEMPLATE_ID must be set.")

    def send_otp(self, phone, code):
        try:
            resp = requests.post(
                self.URL,
                params={"template_id": settings.MSG91_TEMPLATE_ID, "mobile": phone.lstrip("+"), "otp": code},
                headers={"authkey": settings.MSG91_AUTH_KEY, "Content-Type": "application/json"},
                json={},
                timeout=10,
            )
            data = resp.json() if resp.content else {}
        except (requests.RequestException, ValueError) as exc:
            raise SMSDeliveryError("SMS service is unreachable. Please try again.") from exc
        if resp.status_code != 200 or data.get("type") != "success":
            logger.warning("MSG91 delivery failed: %s %s", resp.status_code, data)
            raise SMSDeliveryError("Could not send SMS. Please check the number and try again.")


class ConsoleSMSBackend(BaseSMSBackend):
    """Local development only: logs the OTP instead of sending an SMS."""

    def __init__(self):
        if not settings.DEBUG:
            raise ImproperlyConfigured("ConsoleSMSBackend is for development only and cannot run with DEBUG=False.")

    def send_otp(self, phone, code):
        logger.warning("[DEV SMS] to %s: %s", phone, self.message(code))


def get_sms_backend():
    return import_string(settings.SMS_BACKEND)()
