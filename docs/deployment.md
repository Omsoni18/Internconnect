# Deployment guide

Production layout:

| Part | Platform | Directory | Config |
|---|---|---|---|
| React SPA | **Vercel** | `frontend/` | `frontend/vercel.json` |
| Django API | **Render** *or* **Railway** | `backend/` | `render.yaml` / `backend/railway.json`, `backend/Dockerfile` |
| Database | Render PostgreSQL / Railway PostgreSQL / any managed Postgres 14+ | | `DATABASE_URL` |
| Uploads | Backblaze B2 in production; AWS S3 or Cloudflare R2 also work (S3-compatible, private bucket) | | `USE_S3=True` + `AWS_*` |

> **Why object storage?** Render and Railway containers have ephemeral disks, so files written there disappear on every deploy. Resumes, logos and verification documents therefore go to a **private** S3/R2 bucket. Public images are served with short-lived signed URLs. Private files are streamed only through permission-checked API endpoints. (If you'd rather attach a Render persistent disk, set `USE_S3=False` and point `MEDIA_ROOT` / `PRIVATE_MEDIA_ROOT` at the disk mount.)

---

## 1. Prepare the external services

### PostgreSQL
Render and Railway both create it for you (below). With any other provider, copy its connection string into `DATABASE_URL`. Set `DB_SSL_REQUIRE=True` if it requires SSL.

### File storage (Backblaze B2, Cloudflare R2 or AWS S3)
1. Create a bucket, for example `internconnect-uploads`. Keep **Block all public access ON**.
2. Create an access key limited to that bucket (`s3:GetObject`, `s3:PutObject`, `s3:DeleteObject`, `s3:ListBucket`).
3. Set `AWS_STORAGE_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_S3_REGION_NAME` (for example `ap-south-1`).
   For **R2**, also set `AWS_S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com` and `AWS_S3_REGION_NAME=auto`.
   For **Backblaze B2** (production; no payment card needed), set `AWS_S3_ENDPOINT_URL=https://s3.<region>.backblazeb2.com` and `AWS_S3_REGION_NAME=<region>`.
   Deploy with `USE_S3=False` first: the server tests the bucket on boot (`manage.py check_storage`) and shows the result under `"storage"` on `/api/v1/status/data/`. Set `USE_S3=True` once it says `OK`. Step by step: [cloudflare.md §5](cloudflare.md#5-r2-file-storage-private-bucket-works-without-a-custom-domain) (R2) or §5b (Backblaze B2).

### Email (SMTP)
Any SMTP provider works (SendGrid, Amazon SES, Postmark, Zoho, …). Set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and `DEFAULT_FROM_EMAIL`, and configure SPF and DKIM for the sending domain. Verification, password-reset and notification emails link to `FRONTEND_URL`.

### Google sign-in
1. Google Cloud Console → *APIs & Services* → *OAuth consent screen*. Choose External, with scopes `email`, `profile` and `openid`.
2. *Credentials* → *Create credentials* → *OAuth client ID* → **Web application**.
3. **Authorised JavaScript origins:** your Vercel URL and custom domain (for example `https://internconnect.vercel.app`), plus `http://localhost:5173` for development. No redirect URI is needed: the app uses Google Identity Services in popup mode.
4. Set `GOOGLE_OAUTH_CLIENT_ID` **on the API**. The frontend reads it from `/api/v1/auth/config/`, so there's no frontend variable to set. The backend verifies every ID token's signature, audience (this client ID), issuer, expiry and `email_verified` claim.

### Phone OTP (SMS)
- **Twilio:** `SMS_BACKEND=accounts.sms.TwilioSMSBackend` with `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and either `TWILIO_MESSAGING_SERVICE_SID` (recommended) or `TWILIO_FROM_NUMBER`. Indian numbers need DLT-registered sender IDs and templates.
- **MSG91:** `SMS_BACKEND=accounts.sms.MSG91SMSBackend` with `MSG91_AUTH_KEY` and `MSG91_TEMPLATE_ID`. The template must be DLT-approved and contain `##OTP##`.
- Codes are generated, hashed, rate-limited and verified by InternConnect. The provider only delivers them. To turn phone sign-in off, set `PHONE_LOGIN_ENABLED=False`.

---

## 2. Deploy the API

### Option A: Render (Blueprint)
1. Push the repo to GitHub.
2. Render dashboard → **New** → **Blueprint** → select the repo. `render.yaml` creates:
   - `internconnect-db`: PostgreSQL.
   - `internconnect-api`: Docker web service from `backend/`, with health check `/api/v1/health/`.
   - `internconnect-close-expired`: daily cron job that closes listings past their deadline and notifies companies.
   - `internconnect-shared`: env group with generated `SECRET_KEY` and `JWT_SIGNING_KEY`.
3. Fill in the variables marked *sync: false*: `FRONTEND_URL`, `FRONTEND_ORIGINS`, email, Google, Twilio and S3. Deploy.
4. On every start the container runs `migrate`, `check --deploy` and then Gunicorn (`backend/start.sh`).
5. Create the first admin: service → **Shell** → `python manage.py createsuperuser`.
6. Note the URL, for example `https://internconnect-api.onrender.com`.

### Option B: Railway
1. **New Project** → **Deploy from GitHub repo** → select the repo.
2. In the service settings set **Root Directory = `backend`**. Railway picks up `backend/railway.json` (Dockerfile build, health check, restart policy).
3. **+ New** → **Database** → **PostgreSQL**. In the API service's Variables, add `DATABASE_URL=${{Postgres.DATABASE_URL}}`.
4. Add the remaining variables from `backend/.env.example`. At minimum: `SECRET_KEY`, `DEBUG=False`, `FRONTEND_URL`, `FRONTEND_ORIGINS`, `NUM_PROXIES=2`, email, S3, and SMS/Google if used. `ALLOWED_HOSTS` automatically includes `RAILWAY_PUBLIC_DOMAIN`.
5. **Settings → Networking → Generate Domain.**
6. Daily expiry job: add a second service from the same repo with root `backend`, start command `python manage.py close_expired_internships` and cron schedule `40 18 * * *` (00:10 IST), sharing the same variables.
7. Create an admin: `railway run python manage.py createsuperuser`, or use the service shell.

Check the API is up: `https://<api-host>/api/v1/health/` should return `{"status":"ok","database":"ok"}`.

---

## 3. Deploy the frontend on Vercel

1. Point the proxy at your API and commit:
   ```bash
   cd frontend
   npm run set-backend -- https://internconnect-api.onrender.com
   git commit -am "Point Vercel proxy at production API" && git push
   ```
   This rewrites the `/api/*` and `/media/*` targets in `vercel.json`. The build **fails on purpose** if they still contain the placeholder, so a misconfigured deploy never goes live.
2. Vercel → **Add New Project** → import the repo → **Root Directory: `frontend`**. The framework preset is Vite. Build and output settings come from `vercel.json`.
3. Leave `VITE_API_URL` **unset** (proxy mode). Deploy.
4. Copy the Vercel URL (and any custom domain) into the API's `FRONTEND_URL` and `FRONTEND_ORIGINS`, then redeploy the API.

`vercel.json` also:
- Serves the SPA fallback (`/(.*)` → `index.html`).
- Sets security headers: CSP allowing only Google Identity Services, HSTS, `X-Frame-Options`, a COOP setting that lets the Google popup work, and `nosniff`.
- Caches hashed assets for a year.

The API marks every personal response `Cache-Control: private, no-store`, so Vercel's CDN never caches user data. Only `/meta/` and `/auth/config/` are publicly cacheable, for 5 minutes.

### Direct cross-origin mode (optional)
If you don't want Vercel to proxy the API, set `VITE_API_URL=https://<api-host>` in Vercel. On the API set `REFRESH_COOKIE_SAMESITE=None` and `NUM_PROXIES=1`, and keep `FRONTEND_ORIGINS` set (CORS with credentials is limited to those origins). Browsers that block third-party cookies (Safari by default) won't keep users signed in across reloads in this mode. Proxy mode avoids that, which is why it's the default.

---

## 4. Environment variables

**Backend:** see `backend/.env.example` for the full list with comments. Required in production:

| Variable | Example | Notes |
|---|---|---|
| `SECRET_KEY` | generated | Signs sessions, email links and OTP hashes |
| `DEBUG` | `False` | |
| `DATABASE_URL` | `postgres://…` | Injected by Render/Railway |
| `ALLOWED_HOSTS` | `.onrender.com` | Platform hostname is added automatically |
| `FRONTEND_URL` | `https://internconnect-go.vercel.app` | Used in email links |
| `FRONTEND_ORIGINS` | `https://internconnect-go.vercel.app` (comma-separate more, e.g. a custom domain) | CORS, CSRF and Origin checks; also the hostnames Turnstile tokens may come from |
| `NUM_PROXIES` | `2` | Vercel plus the platform edge; gives correct client IPs for rate limits and audit logs |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | | SMTP |
| `USE_S3`, `AWS_*` | | Upload storage |
| `GOOGLE_OAUTH_CLIENT_ID` | `…apps.googleusercontent.com` | Optional |
| `SMS_BACKEND`, `TWILIO_*` / `MSG91_*` | | Optional; needed for phone login |
| `WEATHER_ENABLED` | `True` | Optional; weather and air quality on the map (Open-Meteo). Free API is non-commercial only. `WEATHER_URL` / `AIR_QUALITY_URL` point to a paid or self-hosted Open-Meteo |

**Companies map (`/map`):** open-source stack only, no Google services. Details and provider swaps are in [maps.md](maps.md).
- *Database:* the `core.0004_postgis` migration runs `CREATE EXTENSION postgis`. Neon, Render Postgres, Railway and Supabase allow this for the database owner. On a self-managed server, run it once as a superuser.
- *Map tiles:* OpenFreeMap (Standard / Light / Dark) and Esri imagery (Satellite), overridable with `VITE_MAP_STYLE_*` and `VITE_MAP_SATELLITE_*` in Vercel.
- *Search, reverse geocoding and routes:* Photon and FOSSGIS OSRM through the API (`/api/v1/geo/search|reverse|route/`), cached and rate-limited by `THROTTLE_GEO`. Set `GEOCODER_URL`, `REVERSE_GEOCODER_URL` and `ROUTER_URL` to your own servers before real traffic.
- *Terrain layer:* elevation tiles from Mapzen/Tilezen on AWS Open Data, loaded by the browser (no key). Set `VITE_MAP_TERRAIN_TILES` on Vercel to use another Terrarium-encoded source.
- *Borders, nearby places and offices data:* run **Actions → OSM offices → Run workflow** once after deploying (then monthly by itself). It opens a pull request with `backend/data/osm/` (offices, nearby places, `admin_areas.json.gz` borders); after merging, Render imports them in the background on the next boot (`[borders]`, `[amenities]` lines in the log). `DETAIL_STATES` in the workflow (default `Gujarat`) sets which states get taluka, city and ward borders.
- *Official borders (Survey of India):* run **Actions → Survey of India borders → Run workflow** once (then monthly by itself). It publishes the village map tiles to the `soi-villages` release (used straight away, no deploy needed) and opens a pull request with `backend/data/soi/` (states, districts, sub-districts); merge it and Render imports them on the next boot. `VILLAGE_TILES_URL` points the server at another copy of the tiles if needed.
- *PIN codes:* a full 6-digit PIN in the map search is looked up with Nominatim's postcode search (`BOUNDARY_URL`, default nominatim.openstreetmap.org, 1 request/s, cached 30 days).
- *Real offices:* `IMPORT_OSM_CITIES=all` on the first boot (free plan) or `python manage.py import_osm_places --all-cities` imports OpenStreetMap offices (ODbL) shown as "Not on InternConnect yet".

**Security add-ons:** Cloudflare Turnstile (`TURNSTILE_SITE_KEY` + `TURNSTILE_SECRET_KEY`, both or neither) and object storage (Backblaze B2 in production, or R2) work on the current `.vercel.app` / `.onrender.com` addresses; WAF, DNS and cache rules need a custom domain. All are covered in [cloudflare.md](cloudflare.md). `GET /api/v1/status/data/` shows whether Turnstile is on and which storage is in use.

**Frontend:** see `frontend/.env.example`. Nothing is required in proxy mode. `VITE_API_URL` is only used for direct mode. Only `VITE_*` variables reach the browser, so never put secrets there.

---

## 5. Go-live checklist

- [ ] `https://<api>/api/v1/health/` returns `ok`. The deploy log shows `check --deploy` passing.
- [ ] Sign up with email, receive the verification email, and the link opens your Vercel domain.
- [ ] Reload the page while signed in and stay signed in (refresh cookie works through the proxy).
- [ ] Google button appears and signs in (JavaScript origin authorised).
- [ ] Phone OTP arrives (DLT template approved).
- [ ] Upload a resume, then re-deploy the API: the file is still downloadable (object storage works).
- [ ] Admin at `/staff` approves a test company verification.
- [ ] The cron job ran (check its logs the next day).
- [ ] PostgreSQL backups are enabled, and versioning or lifecycle rules are set on the bucket.
- [ ] The privacy policy and terms (`frontend/src/pages/public/StaticPages.tsx`) have been reviewed for DPDP Act compliance.
