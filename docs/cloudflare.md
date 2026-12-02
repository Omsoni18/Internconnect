# Cloudflare setup (DNS, SSL, WAF, Turnstile, R2, caching)

This guide assumes the frontend runs on **Vercel** and the API on **Render** (or Railway), with your own domain, for example `internconnect.in`. Replace it with yours everywhere. Cloudflare needs a domain you own. Without one, skip DNS/WAF; Vercel and Render already provide HTTPS and DDoS protection.

Use the record values your hosting providers show you. Don't copy IP addresses from guides.

## 1. Domain and DNS

Target layout:

| Hostname | Points to | Proxy |
|---|---|---|
| `internconnect.in` | Vercel (A record value from Vercel → Settings → Domains) | DNS only (grey) |
| `www.internconnect.in` | Vercel (CNAME value from Vercel) → redirects to the apex | DNS only (grey) |
| `api.internconnect.in` (optional) | Render (CNAME `<service>.onrender.com`, from Render → Settings → Custom Domains) | Proxied (orange) for WAF, or DNS only |
| `static.internconnect.in` (optional) | R2 public bucket custom domain (only if you serve public images from R2) | Proxied |

Steps:
1. Cloudflare dashboard → **Add a domain** → Free plan. Keep any existing MX/TXT records (email).
2. At your registrar, replace the nameservers with the two Cloudflare shows. Wait for "Active".
3. **Vercel:** Project → Settings → Domains → add `internconnect.in` (+ `www` redirect). Add the records Vercel lists (A / CNAME / `_vercel` TXT) in Cloudflare DNS as **DNS only**. Vercel issues the certificate itself; proxying Vercel through Cloudflare is not recommended by Vercel.
4. **API subdomain (optional):** Render → Settings → Custom Domains → `api.internconnect.in`, then add the CNAME Render shows. Keep it **DNS only** until Render shows the certificate as issued; then you may switch it to **Proxied** to get the WAF on API traffic.

   The site works without an API subdomain: the frontend calls `/api/...` on its own domain and Vercel forwards to Render (`vercel.json` rewrites). If you proxy `api.` through Cloudflare, either keep using the Vercel rewrite (point it at `https://api.internconnect.in`) or switch to direct mode (`VITE_API_URL`) and add the domain to `FRONTEND_ORIGINS`.
5. **Render env:** `FRONTEND_URL=https://internconnect.in`, `FRONTEND_ORIGINS=https://internconnect.in,https://www.internconnect.in`, and add `api.internconnect.in` to `ALLOWED_HOSTS` if used. If the API is proxied by Cloudflare, increase `NUM_PROXIES` by one so client IPs (rate limits, audit logs) stay correct.

## 2. SSL/TLS

- **SSL/TLS → Overview:** `Full (strict)`. Vercel and Render both serve valid certificates.
- **Edge Certificates:** Always Use HTTPS **on**; Automatic HTTPS Rewrites **on**; Minimum TLS **1.2**; TLS 1.3 **on**.
- **HSTS:** turn on only after every hostname loads over HTTPS. Start with `max-age=86400` and no preload. Raise to 6–12 months once stable. (Vercel also sends HSTS from `vercel.json`, and Django sends it from the API when `DEBUG=False`.)
- Cookies: the refresh token cookie is already `Secure; HttpOnly; SameSite=Lax`, scoped to `/api/v1/auth/`.

## 3. WAF and protection (proxied hostnames)

**Security → WAF → Managed rules:** enable the Cloudflare Managed Ruleset (free plan: "Free Managed Ruleset"). It covers common SQL injection, XSS and known exploits.

**Security → Bots:** Bot Fight Mode **on**. Avoid "Block AI bots" options that also block social link previews unless you want that.

**Security → WAF → Custom rules** (adjust paths if your API is on a subdomain):

| Name | Expression | Action |
|---|---|---|
| Block non-India admin (optional) | `(http.request.uri.path contains "/django-admin/" and ip.geoip.country ne "IN")` | Block |
| Challenge suspicious auth | `(http.request.uri.path contains "/api/v1/auth/" and cf.threat_score gt 10)` | Managed Challenge |
| Only API methods | `(starts_with(http.request.uri.path, "/api/") and not http.request.method in {"GET" "POST" "PATCH" "PUT" "DELETE" "OPTIONS" "HEAD"})` | Block |

**Security → WAF → Rate limiting rules** (free plan allows one; paid plans more). Start with:

| Path | Threshold | Action |
|---|---|---|
| `/api/v1/auth/` (login, register, password reset, OTP) | 20 requests / 1 minute / IP | Block 10 minutes |
| `/api/v1/applications/` POST, `/reviews/` POST, upload endpoints | 30 / minute / IP | Managed challenge |

The API also enforces its own limits (DRF throttles: `THROTTLE_AUTH`, `THROTTLE_GEO`, and others), django-axes lockout after 5 failed logins, upload size and type validation, image re-encoding with EXIF stripped, and private storage for resumes and verification documents. Cloudflare is an extra layer, so legitimate traffic stays well below these numbers.

## 4. Turnstile (bot checks)

1. Cloudflare → **Turnstile** → Add widget → name "InternConnect" → hostnames: `internconnect.in`, `www.internconnect.in`, your `*.vercel.app` URL → Widget mode **Managed**.
2. Copy the **Site key** and **Secret key** into Render as `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY`. Both go on the API: the frontend reads the site key from `/api/v1/auth/config/`, so nothing is added to Vercel and the secret never reaches the browser.
3. Redeploy. The check then appears on student and company sign-up, password reset, phone OTP requests and review submission, and on sign-in after 2 failed attempts (`TURNSTILE_LOGIN_AFTER_FAILURES`). Tokens are verified server-side against `challenges.cloudflare.com/turnstile/v0/siteverify`.
4. The CSP in `vercel.json` already allows `https://challenges.cloudflare.com` for scripts and frames.

## 5. R2 file storage

Use R2 for resumes, profile photos, company logos, gallery and cover images, and verification documents. R2 is free up to 10 GB but **requires a payment card** on the Cloudflare account.

1. Cloudflare → **R2** → Create bucket `internconnect-media` (location: Asia-Pacific). Leave **public access off**.
2. R2 → **Manage API tokens** → Create token with **Object Read & Write** on that bucket only. Note the Access Key ID, Secret and the S3 endpoint `https://<account-id>.r2.cloudflarestorage.com`.
3. Render env:
   ```
   USE_S3=True
   AWS_STORAGE_BUCKET_NAME=internconnect-media
   AWS_ACCESS_KEY_ID=...
   AWS_SECRET_ACCESS_KEY=...
   AWS_S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
   AWS_S3_REGION_NAME=auto
   ```
4. How access works:
   - Public images (logos, gallery) are under `public/` and served by **time-limited signed URLs** (1 hour, `AWS_QUERYSTRING_EXPIRE`).
   - Resumes and verification documents are under `private/` and never get a URL. The API streams them only to the owner, the company the student applied to, or an admin, after a permission check, with `Cache-Control: private, no-store`.
   - Credentials exist only in Render. Nothing about R2 is in the frontend.
5. Optional: to serve public images from `static.internconnect.in`, add a custom domain to the bucket and put the images behind it. The default signed-URL setup doesn't need this.

## 6. Caching and performance

Proxied hostnames get Brotli, HTTP/2 and HTTP/3 automatically (**Speed → Optimization** and **Network**: make sure HTTP/3 and 0-RTT are on).

Origin cache headers already decide what may be cached:

| Response | Header sent | Cloudflare |
|---|---|---|
| Hashed JS/CSS (`/assets/*`, Vercel) | `public, max-age=31536000, immutable` | Cached |
| `index.html` | `no-cache` | Revalidated |
| Public API: `/meta/`, `/auth/config/`, `/companies/map/` (60 s), `/places/map/` (5 min) | `public, max-age=…` | Cache with **Cache Rules → Eligible, respect origin TTL** |
| Everything else under `/api/` (dashboards, applications, auth, resumes) | `private, no-store` / `no-store` | **Never cached** |

Recommended **Cache Rules**:
1. `starts_with(http.request.uri.path, "/api/") and not http.request.uri.path in {"/api/v1/meta/" "/api/v1/auth/config/" "/api/v1/companies/map/" "/api/v1/places/map/"}` → **Bypass cache**.
2. Those four public paths → **Eligible for cache, use origin Cache-Control**.

New jobs, internships and company updates appear within those short TTLs (≤ 5 minutes), so no manual purge is needed. If you raise TTLs, purge by URL from **Caching → Configuration** after big changes.

## 7. CORS and CSRF

Configured in Django from `FRONTEND_ORIGINS`: CORS allow-list, CSRF trusted origins, and an Origin check on cookie-authenticated endpoints. CORS is not authentication: every endpoint still requires a valid JWT and role check.

## 8. Verify (do each separately)

- [ ] **DNS:** `dig internconnect.in` returns Vercel's address; `www` redirects to the apex.
- [ ] **SSL:** https://www.ssllabs.com/ssltest/ shows A or better; `http://` redirects to `https://`.
- [ ] **WAF:** Security → Events shows managed rules evaluating; a request with `?q=<script>` to a proxied host is challenged or blocked.
- [ ] **Rate limit:** 25 quick wrong logins from one IP get blocked; the app shows a friendly lockout message.
- [ ] **Turnstile:** the widget shows on sign-up; submitting without solving it returns "Please complete the security check".
- [ ] **R2:** upload a logo and see it load; download a resume as the company (works) and open its URL signed out (fails).
- [ ] **Caching:** `curl -I https://internconnect.in/api/v1/meta/` shows `cf-cache-status: HIT` on the second call; `/api/v1/auth/me/` never shows HIT.
