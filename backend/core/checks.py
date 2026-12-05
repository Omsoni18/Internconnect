"""Deploy-time checks for the Cloudflare integrations (run by `manage.py check --deploy` in start.sh).

Errors stop the deploy, so they are reserved for settings that would break sign-up or uploads;
an unconfigured (off) integration is only a warning.
"""
from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=True)
def turnstile_check(app_configs, **kwargs):
    site, secret = bool(settings.TURNSTILE_SITE_KEY), bool(settings.TURNSTILE_SECRET_KEY)
    if site and not secret:
        return [Error("TURNSTILE_SITE_KEY is set but TURNSTILE_SECRET_KEY is not.",
                      hint="Add the secret key in Render, or remove the site key. Until both are set the "
                           "bot check stays off.", id="internconnect.E001")]
    if secret and not site:
        return [Error("TURNSTILE_SECRET_KEY is set but TURNSTILE_SITE_KEY is not.",
                      hint="Add the site key in Render, or remove the secret key.", id="internconnect.E002")]
    if not secret:
        return [Warning("Cloudflare Turnstile is off (no TURNSTILE_SITE_KEY / TURNSTILE_SECRET_KEY).",
                        hint="Sign-up, password reset, OTP and reviews run without a bot check.",
                        id="internconnect.W001")]
    return []


@register(Tags.security, deploy=True)
def storage_check(app_configs, **kwargs):
    if not getattr(settings, "USE_S3", False):
        return [Warning("Uploads are stored on the server's disk (USE_S3 is off).",
                        hint="On Render's free plan the disk is wiped on every deploy, so resumes, photos and "
                             "logos disappear. Configure Cloudflare R2 (docs/cloudflare.md).",
                        id="internconnect.W002")]
    return []
