# Architecture

## Components

```
┌──────────────────────── Vercel ────────────────────────┐        ┌──────────── Render / Railway ────────────┐
│  frontend/ (static React build, CDN)                   │        │  backend/ Docker: Gunicorn + Django      │
│   /assets/*  immutable, 1-year cache                   │  /api  │   /api/v1/*   DRF JSON API               │
│   /*         SPA fallback → index.html                 │ ─────► │   /media/*    public uploads (if no S3)  │
│   /api/*, /media/*  → rewrite (reverse proxy) ─────────┼────────┤   /django-admin/  database admin         │
└────────────────────────────────────────────────────────┘        │   cron: close_expired_internships        │
                                                                   └───┬──────────┬──────────┬───────────┘
                                                                       │          │          │
                                                        PostgreSQL ◄───┘   S3 / R2 ◄┘   SMTP, Twilio/MSG91,
                                                                                         Google token certs
```

### Frontend (`frontend/`)
- React 19, React Router 7, TypeScript and Vite. Styling is Bootstrap 5 CSS plus the InternConnect design system (`src/styles/app.css`). No Bootstrap JavaScript is used: menus and drawers are React state.
- `src/lib/api.ts` is the only place that talks to the backend. It handles:
  - the bearer token, `credentials: "include"` and `X-Requested-With`;
  - a single-flight silent refresh on 401, then a retry;
  - authenticated file downloads (resumes, CSV, `.ics`) as blobs;
  - `mediaUrl()` for local and S3 media.
- `src/lib/auth.tsx` restores the session on load from the refresh cookie. `useApi()` waits for that restore before fetching, so personalised data is never fetched anonymously by mistake.
- `src/lib/meta.tsx` loads reference data (`/meta/`: categories, cities, states, every choice list) and auth options (`/auth/config/`) once. All dropdowns are driven by the API.
- Route guards: `RequireAuth role="student" | "company" | "admin"`, plus redirection to onboarding when a Google or phone user has no role yet. The company and admin areas are code-split.

### Backend (`backend/`)
A modular Django project. Each domain app owns its models, serializers, API views and services. All business rules live in services shared by every endpoint (`applications.services`, `notifications.services.notify`, `accounts.services` for OTP, `internships.search`).

| App | Responsibility |
|---|---|
| `accounts` | Custom `User` (UUID; email and/or phone; role; `email_verified`; `google_sub`), JWT issuing, refresh cookie, email verification and reset, Google ID-token login, phone OTP, SMS backends |
| `students` | Profile and preferences, education/experience/projects/certifications, resumes in private storage, dashboard, saved list, permission-checked resume download |
| `companies` | Company profile and logo, verification requests, public page, reviews, reports, dashboard |
| `internships` | Categories, skills, listings, search engine, company listing management, expiry command, `/meta/` and `/home/` |
| `applications` | Application pipeline with allowed transitions and history, company review actions, CSV export |
| `interviews` | Scheduling and rescheduling, student responses, completion feedback, `.ics` |
| `notifications` | In-app notifications plus email after commit |
| `core` | Cities, reports, audit log, upload validators, private storage, pagination, middleware (health, security headers, `no-store`) |
| `adminpanel` | Staff API: stats, users, verifications, companies, categories, moderation, applications, reports, audit log |

## Authentication flow

```
login / verify-email / google / otp/verify / password/reset/confirm
     └─► 200 {access, user}  +  Set-Cookie: ic_refresh=…; HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth/
SPA keeps `access` in memory → Authorization: Bearer <access> on every call (15 min)
401 → POST /auth/refresh/ (cookie + X-Requested-With) → rotated cookie + new access; old refresh blacklisted
page reload → POST /auth/refresh/ restores the session
logout → refresh token blacklisted, cookie cleared
```

- **Google:** the browser gets an ID token from Google Identity Services. The API verifies it with `google-auth` (signature against Google's certs, audience equal to `GOOGLE_OAUTH_CLIENT_ID`, issuer, expiry, `email_verified`). It then links or creates the user by `google_sub` or email.
- **Phone OTP:**
  - 6-digit code from `secrets`; only an HMAC-SHA256 (keyed with `SECRET_KEY`) is stored.
  - Expires after 5 minutes; 5 wrong attempts burn the code.
  - Resend cooldown of 45 seconds; 5 sends per hour per number and 20 per hour per IP; DRF throttle of 6 per minute per IP.
  - Delivery through the configured provider.
- **Email verification:** signed, time-limited (48 h) token linking to `FRONTEND_URL/verify-email`. Sign-in is refused until verified when `EMAIL_VERIFICATION=mandatory`.
- **Password reset:** Django's `default_token_generator` (single use, invalidated by any password change). The response is the same whether or not the email exists.

## Security model

| Concern | Control |
|---|---|
| CSRF | Bearer-token endpoints aren't CSRF-able. The refresh and logout endpoints, which read the cookie, require `X-Requested-With` (forces a CORS preflight cross-site) and an allowed `Origin`. The cookie is `SameSite=Lax`. |
| CORS | `django-cors-headers` restricted to `FRONTEND_ORIGINS`, credentials allowed, limited headers. In proxy mode the browser never makes cross-origin API calls at all. |
| XSS | React escaping. Strict CSP on Vercel (scripts only from self and Google Identity Services). The API sends `default-src 'none'`. No tokens are kept in `localStorage`. |
| SQL injection | ORM only. Search input is tokenised to `\w+` before building the tsquery. |
| Brute force | django-axes lockout (5 failures per user+IP for 1 h), auth throttle 20/min per IP, OTP limits, global anon and user throttles. Counters persist even when a request fails, because `ATOMIC_REQUESTS` is deliberately off. |
| Authorisation | Role permission classes. Every queryset is scoped to the owner (company → its listings and applicants; student → own data). Cross-tenant IDs return 404/403. |
| Uploads | libmagic MIME sniffing, extension must match content, size limits (4 MB resumes and documents, 2 MB images), Pillow verification and dimension cap, random filenames. |
| Private files | Resumes and verification documents live in private storage (S3 prefix `private/` or `PRIVATE_MEDIA_ROOT`). They're streamed only by permission checks: owner, a company the student applied to (revoked on withdrawal), or admin. Company downloads are audit-logged. |
| Caching | Every personal API response is `Cache-Control: private, no-store`, so Vercel's CDN can't cache it. |
| Transport | HSTS, SSL redirect, secure cookies and `SECURE_PROXY_SSL_HEADER` in production. Client IPs come from `X-Forwarded-For` with `NUM_PROXIES` trusted hops. |
| Secrets | Environment variables only. The dev console SMS backend refuses to run with `DEBUG=False`. |
| Audit | `AuditLog` records logins and failures, signups, verification and moderation decisions, status changes, resume downloads, exports and deactivations. |

## Search
`internships/search.py`: a weighted `tsvector` (title A; skills, field and company B; city C; description D) is stored on each listing and GIN-indexed. Queries become prefix `tsquery`s (`data:* & anal:*`), OR-ed with `icontains` on title and company. Distance is computed by PostGIS (`core/spatial.py`, GiST-indexed geography) to the listing's office: its branch, else the company's pinned headquarters in that city, else the city centre. Remote listings get NULL distance and sort last. `near_point=lat,lng` measures from an exact spot ("Use my location"). Signed-in students default to distances from their preferred or current city.

## Design system
A strict 60/30/10 split:
- **60%:** white, off-white `#f7f8fb` and greys `#eef1f6` / `#e2e7ef`.
- **30%:** navy `#0b1d3a` to `#17396d`, blue `#1f56a3`.
- **10%:** orange `#f97316`. Orange buttons use navy text for WCAG AA contrast; small orange text uses `#c2410c`.

Inter variable font, bundled. Accessible labels, focus rings, a skip link and `aria-live` toasts. Responsive from 360 px (filter drawer, scrollable sidebar) to wide desktop.
