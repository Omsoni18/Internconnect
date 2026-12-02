# Testing

Three layers run on every push to `main` (GitHub Actions, `.github/workflows/ci.yml`):

| Layer | What | Command |
|---|---|---|
| Backend API, permissions, data | Django test suite against **PostgreSQL + PostGIS** (`postgis/postgis:16-3.4`) | `cd backend && python manage.py test tests` |
| Frontend | TypeScript type-check and production build | `cd frontend && npm ci && npm run build` |
| End-to-end | Real Chromium driving the built frontend and the API, with email and SMS read from the backend | `python e2e/test_e2e.py` |

The deployment checklist (`manage.py check --deploy --fail-level WARNING`) and the migration check (`makemigrations --check`) also run in CI.

## Running locally

```bash
docker compose up -d db                         # PostGIS 16
cd backend && pip install -r requirements.txt
python manage.py migrate && python manage.py test tests
```

Without Docker, install `postgresql-16-postgis-3` and run `CREATE EXTENSION postgis;` as a superuser in both your database and `template1` (test databases are created from it).

For the end-to-end run, start the API with `DEBUG=True`, `EMAIL_BACKEND=django.core.mail.backends.filebased.EmailBackend` and `SMS_BACKEND=accounts.sms.ConsoleSMSBackend`, then start the frontend (`npm run build && npm run preview` or `npm run dev`) and run:

```bash
E2E_BASE=http://127.0.0.1:4173 E2E_MAILDIR=backend/sent_emails E2E_API_LOG=/tmp/api.log \
E2E_ADMIN_EMAIL=admin@example.com E2E_ADMIN_PASSWORD=... python e2e/test_e2e.py
```

Screenshots land in `/tmp/e2e-shots` (uploaded as a CI artifact).

## What is covered

### Backend (`backend/tests/`)

| File | Covers |
|---|---|
| `test_auth_api.py` | Sign-up, email verification, login, lockout, refresh cookie, password reset, OTP, Google, roles, private-file headers |
| `test_workflow_api.py` | Listing create / edit / publish / close / delete, validation, cross-company isolation, applications, status transitions, interviews |
| `test_search_api.py` | Full-text search, filters, sorting |
| `test_jobs_branches_api.py` | Jobs (salary, types), offices (CRUD, pin inside India and within 75 km of its city, ownership) |
| `test_map_api.py`, `test_places_api.py` | Map companies, OSM offices, claims |
| `test_spatial_and_listings_v3.py` | **PostGIS** radius / nearest-first / viewport for companies (HQ and branches), OSM offices and listings; pause and resume; new job types; multi-office roles with office choice; screening questions; recruiter info; Turnstile (disabled, signup, reset, login after failures); company analytics |
| `test_geo_api.py` | Photon search (India bbox, Gujarat bias), reverse geocoding, OSRM routes with alternatives, validation, outage handling, no Google modes |
| `test_reviews_api.py` | Review eligibility, one per student, edit window, company reply, reports and auto-hide, helpful votes, moderation |
| `test_gallery_api.py` | Photo upload validation, EXIF stripping, ordering, permissions |
| `test_admin_api.py` | Staff console permissions and actions |
| `test_email_backend.py` | Brevo HTTPS email backend |

**Permission tests:** each app's tests include "other company / student / anonymous" cases (404 or 403), so one company can't read another's applicants, students can't open company or admin endpoints, and resumes download only for the owner, the company applied to, or admins.

### End-to-end (`e2e/test_e2e.py`, 21 steps)

1. Public homepage and search render from the API
2. Company signs up with email and is told to verify (real email link)
3. Session survives a reload (httpOnly refresh cookie)
4. Company completes profile and uploads a logo
5. Unverified company: listing is saved as a draft
6. Company submits verification documents
7. Admin approves the company in the staff console
8. Verified company publishes the listing
9. Student signs up with mobile OTP and chooses a role
10. Student fills in profile, education and preferences
11. Student searches with filters and opens the listing
12. Apply: no resume → upload (fake rejected, real PDF accepted) → submit
13. Company sees the applicant, downloads the resume, schedules an interview
14. Student confirms the interview and downloads the calendar file
15. Company selects the candidate; student sees the result
16. Student reviews the company (Reviews tab); company replies; CSV export
17. Company adds an office (pin on the map), posts a job there; student applies from /jobs
18. **Student finds nearby jobs with a PostGIS radius search, opens the job and the company's Jobs / Locations / Reviews tabs; company pauses and resumes the job; analytics page**
19. Password reset by email, then sign in with the new password
20. Role guards: a student can't open company or admin pages
21. Mobile layout renders (home, search filters)

The test fails on any browser console error or uncaught exception. Map styles are served from a tiny offline style so map behaviour doesn't depend on the tile CDN.

### Responsive UI

All 45 routes (public, student, company, admin) are checked for horizontal overflow at 320, 360, 414, 768, 1024 and 1440 px, with full-page screenshots at phone width. Run `python e2e/responsive_audit.py` (see its docstring for the account variables) against any environment; it exits non-zero if a page overflows.

## Manual checks that need real services

These depend on third-party accounts, so CI can't run them. Do them on the live site after each infrastructure change:

- **Map:** tiles load in all four styles; "Near me" asks for permission and, if denied, manual search still works; a Drive route draws with steps and alternatives; Cycle and Walk return routes.
- **Search:** "Dabhoi", "Vadodara 390007", "Alkapuri" and "Gandhinagar" return Gujarat results first.
- **Email:** sign-up verification and password reset arrive (Brevo).
- **Cloudflare:** DNS, SSL, WAF, Turnstile, R2 and caching, as listed in [cloudflare.md](cloudflare.md) §8.
