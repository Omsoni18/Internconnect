import logging


class APISecurityHeadersMiddleware:
    """Hardening headers for API responses.

    `Cache-Control: no-store` matters on Vercel: external rewrites honour upstream
    caching headers, so personal API data must never be cacheable at the CDN.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            public = (request.method == "GET" and response.status_code == 200
                      and response.get("Cache-Control", "").startswith("public"))
            if not public:
                # Everything except explicitly public reference data (meta, auth config).
                response["Cache-Control"] = "private, no-store"
            response.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            response.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        return response


class HealthCheckMiddleware:
    """Answer /api/v1/health/ before host validation and HTTPS redirects.

    Platform health checkers (Render, Railway) call the container directly with
    their own Host header over plain HTTP; this keeps them from getting 400/301.
    """

    PATH = "/api/v1/health/"
    # Liveness only - never touches the database, so uptime pingers and the platform health
    # check keep the web server awake without waking a scale-to-zero database (Neon free plan).
    PING = "/api/v1/ping/"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info == self.PING and request.method in ("GET", "HEAD"):
            from django.http import JsonResponse

            response = JsonResponse({"status": "ok"})
            response["Cache-Control"] = "no-store"
            return response
        if request.path_info == self.PATH and request.method in ("GET", "HEAD"):
            from django.db import connection
            from django.http import JsonResponse

            try:
                with connection.cursor() as cur:
                    cur.execute("SELECT 1")
            except Exception as exc:
                # Say why, without the database's address or credentials, so an outage can be
                # told apart from a used-up free plan at a glance; full error in the server log.
                logging.getLogger(__name__).exception("health check: database unavailable")
                msg = str(exc).lower()
                reason = ("auth" if "password authentication" in msg or "authentication failed" in msg
                          else "quota" if "quota" in msg or "compute time" in msg or "exceeded the" in msg
                          else "timeout" if "timeout" in msg or "timed out" in msg
                          else "unreachable" if "could not connect" in msg or "connection refused" in msg or "name or service" in msg
                          else "error")
                return JsonResponse({"status": "error", "database": "unavailable", "reason": reason,
                                     "error": type(exc).__name__}, status=503)
            response = JsonResponse({"status": "ok", "database": "ok"})
            response["Cache-Control"] = "no-store"
            return response
        return self.get_response(request)
