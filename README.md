# InternConnect

A local internship discovery and recruitment platform for India. It connects college students and freshers from **every academic field** with **verified companies**.

```
internconnect/
├── frontend/   React 19 + Vite + TypeScript SPA        → deploy to Vercel
├── backend/    Django 5.2 + DRF JSON API + PostgreSQL  → deploy to Render or Railway
├── e2e/        Playwright end-to-end test (real browser, real API, real database)
├── docs/       architecture, API, database (ER diagram), deployment, maps, Cloudflare, testing, launch checklist
├── render.yaml                Render Blueprint (API + Postgres + daily cron)
├── docker-compose.yml         local Postgres + API
└── .github/workflows/ci.yml   backend tests, frontend build, end-to-end test
```

## How the pieces talk

```
Browser ──► https://your-app.vercel.app            (static React build)
              │  /api/*  and /media/*  ── Vercel rewrite (reverse proxy) ──►  https://your-api.onrender.com
              │                                                               Django API ──► PostgreSQL
              │                                                                          ├─► S3 / R2 (uploads)
              │                                                                          ├─► SMTP (emails)
              └─ Google Identity Services (ID token) ──► verified by the API   └─► Twilio / MSG91 (OTP)
```

- **Same-origin API through Vercel's proxy.** The SPA calls `/api/v1/...` on its own domain, and `frontend/vercel.json` forwards those calls to Django. There is no CORS in the request path, and the refresh-token cookie is first-party, so it isn't blocked by Safari's third-party cookie rules. Direct cross-origin calls via `VITE_API_URL` are also supported, with CORS and credentials configured.
- **Authentication:**
  - A JWT access token (15 minutes) is kept **in memory only**.
  - A rotating refresh token sits in an **httpOnly, Secure** cookie scoped to `/api/v1/auth/`, and used tokens are blacklisted.
  - Cookie-authenticated endpoints require `X-Requested-With` and an allowed `Origin`. This is the CSRF defence.
  - Sign-in methods: email/password with real email verification and password reset, **Google** (the backend verifies Google's signed ID token), and **phone OTP** through **Twilio** or **MSG91**.
  - There is no fake login, no simulated OTP and no mock API. A console SMS backend exists only for local development and refuses to start when `DEBUG=False`.

## Features

**Students**
- Profile with education, experience, projects, certifications and skills.
- Preferences: field, city, nearby radius, duration, paid/unpaid, work mode, stipend and joining date.
- Up to 5 private resumes.
- Save, apply, track status, and confirm or reschedule interviews, with `.ics` calendar downloads.

**Companies**
- Profile with logo, cover, gallery, specialisation, public contacts, social links and multiple office branches pinned on a map.
- Document-based verification (GSTIN/CIN, official email domain).
- Internships **and jobs** (full-time, part-time, contract, temporary, freelance, apprenticeship): draft, publish, pause, resume, edit, close and delete; department, working hours, learning outcomes, screening questions, optional recruiter details, and several offices per role (the applicant picks one).
- Reviews page with public replies, and recruiting analytics (funnel, weekly applications, views → applications per listing).
- Applicant pipeline with transition rules, resume download, shortlist/reject, private notes, messages, interview scheduling and CSV export.

**Admins**
- Statistics and sign-up chart.
- Users, company verification, suspension, categories, listing moderation, complaints and audit log.

**Search**
- PostgreSQL full-text search with prefix matching, weighted and GIN-indexed.
- Filters: field, company, location, skills, type, duration, city, state, **distance (PostGIS, from a city or your exact location)**, paid, stipend, salary, work mode, qualification, experience and deadline.
- Sorting by relevance, date, pay, distance or deadline.

**Explore map** (open-source stack, no Google)
- MapLibre GL + OpenStreetMap (Standard / Light / Dark / Satellite), clustered markers, 3D tilt, rotate, reset, full screen, mobile list/map toggle.
- Verified companies and their branches, plus real offices from OpenStreetMap that haven't joined yet (claimable).
- PostGIS radius (5–100 km), nearest-first and viewport queries, with GiST indexes; Photon search and reverse geocoding biased to Gujarat/India; OSRM drive / cycle / walk routes with turn-by-turn steps and alternatives.
- Company pages with Overview, Internships, Jobs, Reviews and Locations tabs; category reviews with company replies, reports and moderation.

## Run locally

Prerequisites: Python 3.12+, Node 20+, PostgreSQL 14+ and libmagic (`apt install libmagic1` / `brew install libmagic`). Alternatively, run `docker compose up -d` for Postgres and the API.

```bash
# 1. Database
createuser -P internconnect   # password: internconnect
createdb -O internconnect internconnect

# 2. API  (http://127.0.0.1:8000)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
#   For local dev set in .env:
#     DEBUG=True  SECRET_KEY=<anything long>  ALLOWED_HOSTS=localhost,127.0.0.1
#     DATABASE_URL=postgres://internconnect:internconnect@127.0.0.1:5432/internconnect
#     FRONTEND_URL=http://localhost:5173  FRONTEND_ORIGINS=http://localhost:5173
#     EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
#     SMS_BACKEND=accounts.sms.ConsoleSMSBackend  USE_S3=False  SECURE_SSL_REDIRECT=False
python manage.py migrate          # also seeds 81 Indian cities, 18 academic fields, 53 skills
python manage.py createsuperuser  # your admin login for /staff
python manage.py runserver

# 3. Frontend  (http://localhost:5173, proxies /api to the API)
cd ../frontend
npm install
npm run dev
```

With the console backends, verification and reset emails and OTP codes are printed in the API terminal.

## Tests

```bash
cd backend && python manage.py test tests        # 89 API tests on PostgreSQL + PostGIS
cd frontend && npm run build                     # type-check + production build
python e2e/test_e2e.py                           # 21-step browser journey (see e2e/test_e2e.py for env vars)
python e2e/responsive_audit.py                   # overflow check of every page at phone → desktop widths
```

GitHub Actions (`.github/workflows/ci.yml`) runs all three on every push and pull request.

## Deploy

See **[docs/deployment.md](docs/deployment.md)** for step-by-step instructions covering Render or Railway for the API, Vercel for the frontend, PostgreSQL, S3/R2 storage, Google OAuth, Twilio/MSG91 and email. Short version:

1. **API:** Render → *New Blueprint* → pick this repo (uses `render.yaml`). On Railway, create a service with root directory `backend` (it uses `backend/railway.json` and the Dockerfile) and add a PostgreSQL plugin.
2. **Frontend:** `cd frontend && npm run set-backend -- https://<your-api-host>`, commit, then import the repo on Vercel with **Root Directory = `frontend`**.
3. Set `FRONTEND_URL` and `FRONTEND_ORIGINS` on the API to your Vercel URL, then create an admin with `python manage.py createsuperuser` from the platform shell.

## Docs

- [docs/architecture.md](docs/architecture.md): components, auth flow, security model, design system
- [docs/api.md](docs/api.md): every REST endpoint
- [docs/database.md](docs/database.md): schema, constraints, indexes, migrations
- [docs/deployment.md](docs/deployment.md): Vercel, Render, Railway, environment variables
- [docs/maps.md](docs/maps.md): map stack, providers, production limits, self-hosting
- [docs/cloudflare.md](docs/cloudflare.md): DNS, SSL, WAF, rate limits, Turnstile, R2, caching
- [docs/testing.md](docs/testing.md): what the automated tests cover and how to run them
- [docs/launch-checklist.md](docs/launch-checklist.md): production launch checklist and paid-service notes
