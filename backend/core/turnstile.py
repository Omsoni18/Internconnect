"""Cloudflare Turnstile (bot check) verification, done on the server.

Enabled when TURNSTILE_SECRET_KEY is set (and TURNSTILE_SITE_KEY for the frontend widget).
Without keys every check passes, so local development and tests need no Cloudflare account.
The browser sends the widget's token as ``turnstile_token`` in the request body.
"""
import json
import logging
import urllib.parse
import urllib.request

from django.conf import settings
from rest_framework.exceptions import APIException

from .audit import client_ip

logger = logging.getLogger(__name__)
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


class TurnstileRequired(APIException):
    """400 with {"detail": ..., "code": "turnstile_required"} so the app can show the widget."""

    status_code = 400

    def __init__(self, message):
        super().__init__({"detail": message, "code": "turnstile_required"})


def enabled():
    return bool(settings.TURNSTILE_SECRET_KEY)


def verify(request, action=""):
    """Raise TurnstileRequired unless the request carries a valid token."""
    if not enabled():
        return
    token = (request.data.get("turnstile_token") or "").strip() if hasattr(request.data, "get") else ""
    if not token:
        raise TurnstileRequired("Please complete the security check.")
    body = urllib.parse.urlencode({"secret": settings.TURNSTILE_SECRET_KEY, "response": token,
                                   "remoteip": client_ip(request) or ""}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(VERIFY_URL, data=body, method="POST"), timeout=6) as r:
            result = json.load(r)
    except Exception as exc:  # Cloudflare unreachable: fail closed, the user can retry
        logger.warning("turnstile verification unavailable: %s", exc)
        raise TurnstileRequired("The security check is unavailable right now. Please try again.")
    if not result.get("success") or (action and result.get("action") not in ("", None, action)):
        logger.info("turnstile rejected (%s): %s", action, result.get("error-codes"))
        raise TurnstileRequired("The security check failed. Please try again.")
