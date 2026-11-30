from .models import AuditLog


def client_ip(request):
    """Client IP honouring NUM_PROXIES trusted reverse proxies (Vercel, Render, Railway)."""
    if request is None:
        return None
    from django.conf import settings

    proxies = settings.REST_FRAMEWORK.get("NUM_PROXIES") or 0
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if proxies and xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-min(proxies, len(parts))]
    return request.META.get("REMOTE_ADDR")


def audit(request, action, target=None, **metadata):
    """Write an audit log entry. `request` may be None for system actions."""
    actor = getattr(request, "user", None) if request else None
    if actor is not None and not actor.is_authenticated:
        actor = None
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target._meta.label_lower if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        target_repr=str(target)[:255] if target is not None else "",
        metadata=metadata,
        ip_address=client_ip(request),
    )
