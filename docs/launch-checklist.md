# Production launch checklist

Tick each item on the live environment. Cost notes call out anything that may need payment.

## Accounts and hosting

| Service | Used for | Free tier | Paid when |
|---|---|---|---|
| GitHub | Source, CI | Free | — |
| Vercel (Hobby) | Frontend | Free, non-commercial use | Commercial use needs Pro |
| Render (free web service) | API | Free; sleeps after 15 min idle (≈50 s cold start) | Starter plan for always-on, Shell, cron jobs |
| Neon | PostgreSQL + PostGIS | Free 0.5 GB, scales to zero | More storage / compute |
| Brevo | Email (HTTPS API) | 300 emails/day | More volume |
| Cloudflare | DNS, SSL, WAF, Turnstile | Free | R2 needs a card (free up to 10 GB); advanced WAF and more rate-limit rules are paid |
| OpenFreeMap / Photon / OSRM / Overpass | Map tiles, search, routing, OSM import | Free community services, fair use | Self-host or a paid provider before heavy traffic ([maps.md](maps.md)) |
| Esri imagery | Satellite layer | Free with attribution for development | ArcGIS Location Platform for commercial use |
| Domain (.in / .com) | Your own address | — | Yearly registration |

## Before launch

**Backend (Render env)**
- [ ] `DEBUG=False`, long random `SECRET_KEY` and `JWT_SIGNING_KEY`
- [ ] `DATABASE_URL` (Neon, pooling off), `DB_SSL_REQUIRE=True`
- [ ] `FRONTEND_URL`, `FRONTEND_ORIGINS` include every real frontend URL
- [ ] `NUM_PROXIES` matches the proxy chain (Vercel = 2; add 1 if Cloudflare proxies the API)
- [ ] `BREVO_API_KEY` (API key starting `xkeysib-`), `DEFAULT_FROM_EMAIL` = a verified Brevo sender; Brevo → Security → authorised IPs deactivated for API keys (Render's IPs change)
- [ ] `EMAIL_VERIFICATION=mandatory`
- [ ] `ADMIN_PASSWORD` removed after the first admin sign-in
- [ ] Health check path `/api/v1/ping/`
- [ ] Optional: `TURNSTILE_SITE_KEY` + `TURNSTILE_SECRET_KEY`; `USE_S3` + R2 keys; `GEOCODER_URL` / `ROUTER_URL` for self-hosted services
- [ ] No Google Maps key anywhere (not used)

**Database**
- [ ] Migrations applied (start.sh runs `migrate`), including `core.0004_postgis` (creates the PostGIS extension)
- [ ] Backups: Neon point-in-time restore window noted; export a manual dump before big changes

**Frontend (Vercel)**
- [ ] `vercel.json` rewrites point at the live API
- [ ] Optional `VITE_MAP_STYLE_*` / `VITE_MAP_SATELLITE_*` overrides
- [ ] Custom domain added; `www` redirects to the apex

**Cloudflare** ([cloudflare.md](cloudflare.md))
- [ ] Nameservers active; DNS records exactly as Vercel/Render show (Vercel records DNS-only)
- [ ] SSL Full (strict), Always HTTPS, TLS ≥ 1.2; HSTS only after everything is HTTPS
- [ ] Managed WAF rules, Bot Fight Mode, auth rate-limit rule
- [ ] Cache rules: bypass `/api/*` except the four public read endpoints

## Content and data

- [ ] Categories reviewed at `/staff/categories`
- [ ] OSM office import done (`IMPORT_OSM_CITIES=all` on first boot, about 15–20 minutes; or `import_osm_places --all-cities`)
- [ ] No test or demo accounts or listings on production (preview seed data is never loaded there)
- [ ] Privacy policy, terms and safety pages read correctly for your organisation

## Smoke test on the live site

- [ ] Student: sign up → verification email → sign in → profile → resume → search (Near me, 25 km) → apply (office choice and questions where present) → My applications (Internships / Jobs tabs)
- [ ] Company: sign up → profile (specialisation, socials, offices with pins) → verification → admin approves → post an internship and a job (department, working hours, screening questions, extra offices) → pause / resume → applicants → shortlist → interview → analytics → reply to a review
- [ ] Map: tiles, clusters, company card, full profile tabs (Overview, Internships, Jobs, Reviews, Locations), Drive / Cycle / Walk routes with steps, List view on a phone, Dark style, Reset view
- [ ] Admin: verifications, map claims, reviews moderation, reports, audit log
- [ ] Every page on a phone: no sideways scrolling
- [ ] Email: verification and password reset arrive (check spam)

## After launch

- [ ] UptimeRobot (or similar) on `/api/v1/ping/` every 5 minutes, which also keeps the free API awake
- [ ] Watch Render logs for `Brevo rejected`, `geo service error` and 5xx responses in the first week
- [ ] Monthly: re-run the OSM import (or the paid cron), review reports, rotate any key that was shared in chat or email
- [ ] Before real traffic: move search and routing to your own Photon / OSRM, or to a paid provider
