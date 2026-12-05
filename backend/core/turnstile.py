"""Cloudflare Turnstile (bot check) verification, done on the server.

Turned on by setting both TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY (Render environment).
The site key reaches the browser through /api/v1/auth/config/; the secret never leaves the server.
Without keys every check passes, so local development and tests need no Cloudflare account; in
production that state is reported by `manage.py check --deploy` and /api/v1/status/data/, never
silent. Setting only one of the two keys is a configuration error that stops the deploy.

The browser sends the widget's token as ``turnstile_token``. Each token is checked with
Cloudflare Siteverify (with a timeout; if Cloudflare can't be reached the request is refused, not
waved through) and must be: present, not too long, accepted by Cloudflare, for the expected
action, issued on one of our own hostnames, and not used before.
"""
import hashlib
import json
import logging
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import APIException

from .audit import client_ip

logger = logging.getLogger(__name__)
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_TOKEN_LENGTH = 2048  # Cloudflare's documented maximum
TIMEOUT_SECONDS = 6
USED_TOKEN_TTL = 600  # tokens are valid for 300 s; remember used ones a little longer


class TurnstileRequired(APIException):
    """400 with {"detail": ..., "code": "turnstile_required"} so the app can show the widget."""

    status_code = 400

    def __init__(self, message):
        super().__init__({"detail": message, "code": "turnstile_required"})


def enabled():
    return bool(settings.TURNSTILE_SECRET_KEY and settings.TURNSTILE_SITE_KEY)


def allowed_hostnames():
    """Hostnames a token may be issued on: the frontend origins (plus any extra configured)."""
    hosts = {urllib.parse.urlsplit(o).hostname for o in getattr(settings, "FRONTEND_ORIGINS", []) or []}
    hosts.add(urllib.parse.urlsplit(getattr(settings, "FRONTEND_URL", "") or "").hostname)
    hosts.update(h.strip().lower() for h in getattr(settings, "TURNSTILE_ALLOWED_HOSTNAMES", []) if h.strip())
    return {h.lower() for h in hosts if h}


def _siteverify(token, request):
    body = urllib.parse.urlencode({"secret": settings.TURNSTILE_SECRET_KEY, "response": token,
                                   "remoteip": client_ip(request) or ""}).encode()
    req = urllib.request.Request(VERIFY_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as r:
        return json.load(r)


def verify(request, action=""):
    """Raise TurnstileRequired unless the request carries a valid, unused token for `action`."""
    if not enabled():
        return
    token = request.data.get("turnstile_token") if hasattr(request.data, "get") else None
    token = token.strip() if isinstance(token, str) else ""
    if not token:
        raise TurnstileRequired("Please complete the security check.")
    if len(token) > MAX_TOKEN_LENGTH:
        raise TurnstileRequired("The security check failed. Please try again.")

    used_key = "turnstile:used:" + hashlib.sha256(token.encode()).hexdigest()
    if cache.get(used_key):
        raise TurnstileRequired("This security check was already used. Please complete it again.")

    try:
        result = _siteverify(token, request)
    except Exception as exc:  # Cloudflare unreachable or bad answer: fail closed, the user can retry
        logger.warning("turnstile verification unavailable: %s", exc)
        raise TurnstileRequired("The security check is unavailable right now. Please try again.")

    codes = result.get("error-codes") or []
    if not result.get("success"):
        logger.info("turnstile rejected (%s): %s", action, codes)
        if "timeout-or-duplicate" in codes:
            raise TurnstileRequired("The security check expired or was already used. Please complete it again.")
        if any(c.startswith(("missing-input-secret", "invalid-input-secret")) for c in codes):
            logger.error("Turnstile secret key is missing or wrong (check TURNSTILE_SECRET_KEY)")
            raise TurnstileRequired("The security check is unavailable right now. Please try again.")
        raise TurnstileRequired("The security check failed. Please try again.")
    if action and result.get("action") not in ("", None, action):
        logger.info("turnstile action mismatch: expected %s, got %s", action, result.get("action"))
        raise TurnstileRequired("The security check failed. Please try again.")
    hosts = allowed_hostnames()
    hostname = (result.get("hostname") or "").lower()
    if hosts and hostname and hostname not in hosts:
        logger.warning("turnstile token from unexpected hostname %s", hostname)
        raise TurnstileRequired("The security check failed. Please try again.")
    cache.set(used_key, 1, USED_TOKEN_TTL)
