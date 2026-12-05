# Cloudflare setup (DNS, SSL, WAF, Turnstile, R2, caching, monitoring)

**Current status (December 2026):** the site runs at `internconnect-go.vercel.app` (frontend, Vercel) and `internconnect-lw8j.onrender.com` (API, Render). A `.vercel.app` address belongs to Vercel, so Cloudflare **can't** manage its DNS, SSL, firewall or cache. Vercel already provides HTTPS, a global CDN and DDoS protection for it. Sections 1–3 and 6 (DNS, SSL, WAF, caching) apply only once you **own a domain** (for example `internconnect.in`); nothing in this repository claims they are active today. **Turnstile (section 4) and object storage (R2, section 5, or Backblaze B2, section 5b) work now, on the current addresses. Production uses Turnstile and Backblaze B2.**

Beginner note: Cloudflare sits between visitors and your servers only for hostnames whose DNS it controls **and** that are set to "Proxied" (orange cloud). "DNS only" (grey cloud) records just point the name at the server; Cloudflare's firewall and cache don't see that traffic.

## 0. Architecture

```mermaid
flowchart LR
    U[Students / companies<br/>browser or phone] -->|https://internconnect.in| CF{{Cloudflare<br/>DNS · SSL · WAF · rate limits · cache}}
    CF -->|DNS only, grey| V[Vercel CDN<br/>React app /assets/*]
    V -->|/api/* rewrite| CFAPI{{Cloudflare proxy<br/>api.internconnect.in}}
    U -.->|optional direct API| CFAPI
    CFAPI -->|Full strict TLS| R[Render<br/>Django + DRF]
    R --> DB[(Neon PostgreSQL<br/>+ PostGIS)]
    R --> R2[(Cloudflare R2<br/>private + public buckets)]
    R --> BR[Brevo email API]
    R --> OSM[Photon · OSRM · Overpass<br/>open map services]
    U -->|map tiles| OFM[OpenFreeMap tiles]
    U -->|Turnstile widget| TS[Cloudflare Turnstile]
    R -->|verify token| TS
```

Without a domain the two Cloudflare boxes disappear: the browser talks to Vercel, and Vercel forwards `/api/*` straight to Render.

### Free vs paid Cloudflare features

| Feature | Free plan | Paid |
|---|---|---|
| DNS, Universal SSL, Always HTTPS, TLS 1.3, HTTP/3, Brotli | ✅ | — |
| DDoS protection (unmetered) | ✅ | — |
| Free Managed Ruleset (SQLi/XSS signatures) | ✅ | Full Cloudflare Managed + OWASP rulesets: Pro+ |
| Custom WAF rules | 5 rules | More on Pro / Business |
| Rate limiting rules | 1 rule (10 s period, IP-based) | More rules, longer periods, more characteristics: Pro+ |
| Bot Fight Mode | ✅ | Super Bot Fight Mode / Bot Management: Pro+ / Enterprise |
| Cache rules | 10 rules | More on paid plans |
| Image optimisation (Polish, resizing) | ❌ | Pro+ / Images subscription |
| Turnstile | ✅ unlimited | — |
| R2 storage | 10 GB + 1M writes + 10M reads per month free; **card required** | Beyond the free tier |
| Web Analytics, Security Events | ✅ (Security Events history is short on Free) | Longer retention, Logpush: Business / Enterprise |
| Health checks / Load balancing | ❌ | Pro+ / add-on |

Plans and limits change, so check Cloudflare's plans page before relying on a paid feature.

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

## 4. Turnstile (bot checks), works on the `.vercel.app` address

Turnstile does not need a custom domain.

1. Cloudflare dashboard → **Turnstile** → **Add widget**.
   - Widget name: `InternConnect`
   - Hostnames: `internconnect-go.vercel.app` (add your own domain here later, if you buy one)
   - Widget mode: **Managed**. Pre-clearance: **No**.
   - Create, then copy the **Site Key** and the **Secret Key**.
2. Render → your API service → **Environment** → add **both**:
   ```
   TURNSTILE_SITE_KEY=<site key>
   TURNSTILE_SECRET_KEY=<secret key>
   ```
   Save; Render redeploys. Nothing is added to Vercel: the frontend reads the site key from
   `/api/v1/auth/config/`, and the secret never leaves the server.
3. Check: `https://internconnect-lw8j.onrender.com/api/v1/status/data/` shows `"turnstile": true`, and the
   sign-up page shows the check.

Where it is used: student and company sign-up, password reset, phone OTP requests, company reviews, and
sign-in after `TURNSTILE_LOGIN_AFTER_FAILURES` (default 2) failed attempts. Google sign-in is not
challenged (Google verifies the person).

What the server checks (`backend/core/turnstile.py`), for every protected request:
- the token is present and at most 2048 characters;
- Cloudflare Siteverify accepts it (6 s timeout; if Cloudflare can't be reached the request is refused, never waved through);
- it was issued for the same form (`action`: signup, login, password_reset, otp, review);
- it was issued on one of our hostnames (the `FRONTEND_ORIGINS` hosts, plus `TURNSTILE_ALLOWED_HOSTNAMES`);
- it hasn't been used before (Cloudflare's `timeout-or-duplicate`, plus a 10-minute local record of used tokens).

Safety switches: setting only one of the two keys stops the deploy (`manage.py check --deploy`, error
`internconnect.E001`/`E002`), because a widget without verification, or verification without a widget,
would be broken. With neither key the check is off, and that is reported as warning `internconnect.W001`
in the deploy log and as `"turnstile": false` on the status page. It is never silently off.

The CSP in `frontend/vercel.json` already allows `https://challenges.cloudflare.com` for scripts and frames.

Testing on a Vercel preview URL: add that hostname to the widget in Cloudflare and to
`TURNSTILE_ALLOWED_HOSTNAMES` on Render. For automated tests Cloudflare publishes test keys that always pass
or always fail; never put them on the production service.

## 5. R2 file storage (private bucket), works without a custom domain

Why: Render's free plan has no permanent disk. Today every resume, photo, logo and verification document
uploaded to the live site is **deleted on the next deploy**. R2 keeps them.

Stored there: student photos and resumes, company logos, cover and gallery images, verification documents.

Cost: R2 is free up to 10 GB of storage, 1 million writes and 10 million reads a month, but Cloudflare
asks for a **payment card** to turn R2 on. Check the current limits on Cloudflare's R2 pricing page.

1. Cloudflare → **R2 Object Storage** → (add a payment method if asked) → **Create bucket**.
   - Name: `internconnect-media`
   - Location: Automatic (or Asia-Pacific)
   - Do **not** turn on Public access or an r2.dev URL. The bucket must stay private.
2. R2 → **Manage API tokens** (Account details → API tokens) → **Create API token**.
   - Permissions: **Object Read & Write**
   - Specify bucket: **internconnect-media only**
   - TTL: Forever (or a date you'll remember to rotate)
   - Create, then copy the **Access Key ID** and **Secret Access Key** (shown once), and the S3 endpoint
     `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` (also on the R2 overview page).
3. Render → API service → **Environment**. Add these, but leave `USE_S3` **False** for now:
   ```
   USE_S3=False
   AWS_STORAGE_BUCKET_NAME=internconnect-media
   AWS_ACCESS_KEY_ID=<Access Key ID>
   AWS_SECRET_ACCESS_KEY=<Secret Access Key>
   AWS_S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
   AWS_S3_REGION_NAME=auto
   ```
   Save. On boot the server runs `manage.py check_storage`: it writes a test file, reads it back, deletes
   it, and confirms the file can't be read without a signature (i.e. the bucket is private).
4. Open `https://internconnect-lw8j.onrender.com/api/v1/status/data/` and look at `"storage"`:
   - `"check": {"note": "OK: bucket internconnect-media is reachable, private, ..."}`: go on to step 5.
   - `"FAILED: ..."`: the note says why (wrong key, wrong endpoint, bucket public, missing permission). Fix it
     in Render; the check runs again on the redeploy.
5. Set `USE_S3=True` and save. After the redeploy, `"storage": {"backend": "s3"}` confirms uploads go to R2.
   Upload a photo and a resume, redeploy, and check they're still there.

How access works:
- Photos, logos, cover and gallery images are stored under `public/` in the private bucket and shown through
  **signed URLs** that expire after 1 hour (`AWS_QUERYSTRING_EXPIRE`). The CSP already allows `https:` images.
- Resumes and verification documents are stored under `private/` and never get a URL. The API streams them
  after a permission check (the student, a company they applied to, or a platform admin; verification
  documents: admins only), with `Cache-Control: private, no-store`.
- File names are random (the original name is kept only in the database for downloads). Size, real file type
  (libmagic) and image content are checked before saving; photos are re-encoded with EXIF removed.
- Credentials live only in Render. Nothing about R2 is in the frontend or the repository.
- If `USE_S3=True` but a credential is missing, the server refuses to start with a message naming the missing
  variable, rather than silently saving to the disk that gets wiped.

Deployment risks:
- Files uploaded before R2 is on are on Render's disk, and the redeploy that switches `USE_S3` on erases
  them. Their database records stay, so those downloads return "not found"; ask the affected users to upload
  again. Switch R2 on early, while there are few users.
- Don't change `AWS_STORAGE_BUCKET_NAME` or delete the bucket later: stored file paths point into it.
- Rotating the R2 token: create a new token, update both keys in Render, then delete the old token.

### 5b. Backblaze B2 instead of R2 (no payment card): what production uses

R2 can't be switched on without a payment card. Backblaze B2 is S3-compatible, has 10 GB free and signs up
without a card, and the code needs no change: the same `AWS_*` settings, `check_storage` test and access
rules apply. **The live site uses B2** (bucket `internconnect-media-om`, region `us-east-005`, since
5 December 2026).

1. Sign up at backblaze.com (B2 Cloud Storage) and pick a region.
2. **Buckets → Create a Bucket**: a globally unique name (e.g. `internconnect-media-<you>`), Files in Bucket:
   **Private**. Note the bucket's **Endpoint**, e.g. `s3.us-east-005.backblazeb2.com`.
3. Optional but recommended: **Lifecycle Settings → Keep only the last version of the file**, so deleted and
   replaced files don't keep using the free 10 GB.
4. **Application Keys → Add a New Application Key**: access to that bucket only, **Read and Write**. Copy
   the `keyID` and `applicationKey` (shown once) straight into Render, never into chats, tickets or the repo.
5. Render → Environment (leave `USE_S3` unset for now):
   ```
   AWS_STORAGE_BUCKET_NAME=<bucket name>
   AWS_ACCESS_KEY_ID=<keyID>
   AWS_SECRET_ACCESS_KEY=<applicationKey>
   AWS_S3_ENDPOINT_URL=https://s3.<region>.backblazeb2.com
   AWS_S3_REGION_NAME=<region>        # the middle of the endpoint, e.g. us-east-005
   ```
   Render shows a notice suggesting OIDC for "AWS keys": that only applies to Amazon AWS, so ignore it.
6. Wait for the redeploy, then check `/api/v1/status/data/` → `"storage"."check"` starts with `OK:`.
7. Add `USE_S3=True`. After that redeploy the status shows `"backend": "s3"`.

Rotating the key: create a new application key, put both new values in Render, save, then delete the old
key in Backblaze. Do the same straight away if a key is ever pasted somewhere it shouldn't be.

Switching between B2 and R2 later: stored file paths are relative to the bucket, so copy all objects across
(for example with `rclone copy`) **before** changing the `AWS_*` values, or existing files will be missing.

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
- [ ] **Caching:** `curl -I https://internconnect.in/api/v1/meta/` shows `cf-cache-status: HIT` on the second call; `/api/v1/me/` never shows HIT.


## 9. Rate limits by endpoint

Cloudflare's free plan allows **one** rate-limiting rule, so use it for sign-in and registration. The API already enforces finer limits itself (DRF throttles, django-axes), which work with or without Cloudflare:

| Endpoint (API v1) | Enforced by the API | Suggested Cloudflare rule (paid plans for all but the first) |
|---|---|---|
| `/api/v1/auth/login/`, `/register/`, `/password/reset/`, `/otp/*` | `THROTTLE_AUTH` 20/min per IP, `THROTTLE_OTP` 6/min, lockout after 5 failed logins (1 h), OTP per-number limits | **Free rule:** `starts_with(http.request.uri.path, "/api/v1/auth/")` with method POST, 20 requests / 10 s per IP → Block 10 s |
| `/api/v1/applications/` (POST) | user throttle 600/min, one application per listing | 20 / 10 s per IP → Managed Challenge |
| `/api/v1/companies/*/reviews/` (POST) | one review per company per student, 30-day edit window | 5 / 10 s → Block |
| Uploads (`/student/resumes/`, `/company/profile/logo/`, `/company/photos/`, verification) | size limits: resumes and documents 4 MB, images 2 MB, gallery photos 8 MB; MIME sniffing; images re-encoded | 10 / 10 s → Block |
| `/api/v1/geo/*` (map search, routes) | `THROTTLE_GEO` 30/min | 60 / 10 s → Managed Challenge |
| everything else under `/api/` | `THROTTLE_ANON` 300/min, `THROTTLE_USER` 600/min | 100 / 10 s → Managed Challenge |

The Google sign-in endpoint (`POST /api/v1/auth/google/`) receives a token from the browser, not a redirect callback, so no WAF skip rule is needed for it. If you add one, put it first.

## 10. Upload safety (and malware scanning)

Already enforced by the API: content-type sniffing with libmagic (the extension must match the real content), size caps, Pillow verification and re-encoding of images (strips EXIF and anything hidden in the file), random file names, private storage for resumes and documents, and permission-checked downloads (owner, a company the student applied to, or an admin; company downloads are audit-logged).

**Not included: antivirus scanning.** There's no free, reliable option on the free hosting tier. When you move to a paid plan, add a scan step, for example ClamAV in a background worker or a scanning API, before a resume becomes downloadable. Keep uploads under a `quarantine/` prefix until they pass, with an R2 lifecycle rule deleting `quarantine/` objects after 1–7 days.

## 11. Monitoring plan

| What | Where | How often |
|---|---|---|
| API up | UptimeRobot (free) on `/api/v1/ping/` every 5 min; Render → Metrics | alerts by email |
| Errors | Render → Logs (filter `ERROR`, `Brevo rejected`, `geo service error`, `[osm-import]`, `[india-places]`) | daily in launch week, then weekly |
| Traffic, bandwidth, cache hit ratio | Cloudflare → Analytics & Logs → Traffic; Vercel → Analytics | weekly |
| Security events (WAF, rate limits, bots) | Cloudflare → Security → Events | daily for the first 2 weeks, then weekly; switch challenges to Block only after 24–48 h of clean events |
| DNS health | Cloudflare → DNS → Records (zone Active); SSL/TLS → Edge Certificates (Active) | after any change |
| Database size | Neon → Usage (free tier 0.5 GB; the India places table is about 170 MB) | monthly |
| Email delivery | Brevo → Transactional → Logs | when users report missing emails |

## 12. Environment variable checklist (no real values here)

| Where | Variable | Notes |
|---|---|---|
| Render | `SECRET_KEY`, `JWT_SIGNING_KEY` | long random strings, never shared |
| Render | `DATABASE_URL`, `DB_SSL_REQUIRE=True` | Neon connection string (pooling off) |
| Render | `DEBUG=False`, `ALLOWED_HOSTS=.onrender.com` (+ `api.<domain>`) | |
| Render | `FRONTEND_URL=https://internconnect-go.vercel.app`, `FRONTEND_ORIGINS=https://internconnect-go.vercel.app` | add a custom domain here too if you buy one (comma separated) |
| Render | `NUM_PROXIES` | 2 behind Vercel; +1 if Cloudflare proxies the API |
| Render | `BREVO_API_KEY` (`xkeysib-…`), `DEFAULT_FROM_EMAIL`, `EMAIL_VERIFICATION=mandatory` | sender must be verified in Brevo |
| Render | `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` (both or neither), optional `TURNSTILE_ALLOWED_HOSTNAMES`, `TURNSTILE_LOGIN_AFTER_FAILURES` | the site key reaches the browser via `/api/v1/auth/config/`; the secret never does |
| Render | `AWS_STORAGE_BUCKET_NAME=internconnect-media`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_ENDPOINT_URL`, `AWS_S3_REGION_NAME=auto`, then `USE_S3=True` once the status page shows the bucket check OK | R2; see section 5 |
| Render | `GOOGLE_OAUTH_CLIENT_ID` | optional Google sign-in |
| Render | `SMS_BACKEND` + Twilio/MSG91 keys | optional phone OTP |
| Render | `IMPORT_OSM_CITIES=all`, `IMPORT_INDIA_PLACES` (default on) | background data imports |
| Render | `GEOCODER_URL`, `REVERSE_GEOCODER_URL`, `ROUTER_URL`, `OVERPASS_URL`, `GEONAMES_URL` | only to replace the default open services |
| Vercel | `VITE_MAP_STYLE_*`, `VITE_MAP_SATELLITE_*` | optional map style overrides; **no secrets ever go in Vercel `VITE_*` variables**, because they end up in browser code |

Placeholders live in `backend/.env.example` and `frontend/.env.example`.

**Maps note:** InternConnect uses open-source maps (MapLibre, OpenStreetMap, Photon, OSRM, PostGIS), so there is no Google Maps key to restrict or bill. Directions hand off to the phone's own maps app (Android lets the user pick Google Maps) or to OpenStreetMap on desktop.

## 13. Security testing checklist

- [ ] `curl -s -o /dev/null -w "%{http_code}" "https://api.<domain>/api/v1/internships/?q=1%27%20OR%201=1--"` returns 200 with no error (parameterised queries) or 403 (WAF): never a 500
- [ ] 25 rapid wrong logins from one IP → blocked (Cloudflare) or "Too many attempts" (API)
- [ ] Upload a `.pdf` that is really an `.exe` → rejected
- [ ] Open a resume URL while signed out, or as another company → 404/403
- [ ] `curl -I https://<domain>/api/v1/me/` → `Cache-Control: private, no-store` and never `cf-cache-status: HIT`
- [ ] `curl -I http://<domain>` → 301 to https
- [ ] Response headers include `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, a `Content-Security-Policy`
- [ ] CORS: `curl -H "Origin: https://evil.example" -I https://api.<domain>/api/v1/meta/` → no `Access-Control-Allow-Origin` for that origin
- [ ] Student can't open `/company/*` or `/staff/*` pages or their API endpoints

## 14. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Zone stuck on "Pending Nameserver Update" | old nameservers still listed, or DNSSEC on at the registrar | keep only Cloudflare's two nameservers; disable DNSSEC at the registrar, re-enable it later from Cloudflare |
| `ERR_TOO_MANY_REDIRECTS` | SSL mode "Flexible", or Vercel records proxied | set Full (strict); keep Vercel records DNS-only |
| Error 526 | origin certificate not valid yet (Render custom domain still issuing) | set `api` to DNS-only until Render shows the certificate, then proxy |
| Vercel "Invalid configuration" | wrong record, or record proxied | copy the exact A/CNAME from Vercel → Domains; grey cloud |
| Sign-in works, but reload logs you out (403 on `/auth/refresh/`) | the frontend URL is missing from `FRONTEND_ORIGINS` | add every frontend URL on Render and redeploy |
| "We couldn't reach the InternConnect server" | API asleep (free plan) or `vercel.json` rewrite points to the wrong host | wait ~50 s, check `/api/v1/health/`, fix the rewrite |
| Verification email missing | Brevo key or sender, or IP blocking | Render Logs → `Brevo`; Brevo → Security → deactivate IP blocking for API keys |
| Map blank or "couldn't load" | tile server slow or blocked by a network or ad blocker | wait or retry; set `VITE_MAP_STYLE_*` to another provider |
| No offices on the map | OSM import still running or failed | Render Logs → `[osm-import]`; it resumes on the next boot |
| A place missing from the place search | India places import not finished | Render Logs → `[india-places]`; resumes on the next boot |
| Legitimate users challenged too often | rule too strict | Security → Events → find the rule → raise the threshold or use Managed Challenge instead of Block |
