# REST API reference (`/api/v1/`)

JSON in, JSON out. Authenticate with `Authorization: Bearer <access>` (see *Auth*). Paginated lists return
`{"count", "page", "num_pages", "results"}` and accept `?page=` and `?page_size=` (≤100). Errors are
`{"detail": "..."}` or `{"field": ["message"]}` with status 400/401/403/404/429.

Throttles (per IP / user): anonymous 300/min, user 600/min, auth endpoints 20/min, OTP 6/min.

## Health and reference data (public)

| Method | Path | Notes |
|---|---|---|
| GET | `/health/` | `{"status":"ok","database":"ok"}`. Used by Render/Railway health checks. |
| GET | `/meta/` | Categories, 81 cities with coordinates, states, and every choice list (work mode, statuses, …). Cacheable for 5 minutes. |
| GET | `/home/` | Homepage stats, categories with live counts, latest listings, top cities |
| GET | `/skills/suggest/?q=` | Skill autocomplete |
| GET | `/auth/config/` | `{google_client_id, phone_login, email_verification}` |

## Auth

| Method | Path | Body | Result |
|---|---|---|---|
| POST | `/auth/register/` | `email, password, full_name, role (student\|company), company_name?` | 201 `{verification_required, email}`, or a login response if verification is off |
| POST | `/auth/verify-email/` | `token` | login response |
| POST | `/auth/resend-verification/` | `email` | 200 (same answer for any email) |
| POST | `/auth/login/` | `email, password` | login response, 401 wrong credentials, 403 `code=email_not_verified`, 429 locked |
| POST | `/auth/google/` | `credential` (GIS ID token) | login response + `is_new` |
| POST | `/auth/otp/request/` | `phone` (10-digit Indian or E.164) | 200 `{phone, expires_in}` |
| POST | `/auth/otp/verify/` | `phone, code` | login response + `is_new` |
| POST | `/auth/refresh/` | *(refresh cookie)* + header `X-Requested-With: XMLHttpRequest` | login response with a rotated cookie |
| POST | `/auth/logout/` | *(cookie)* + `X-Requested-With` | 204, token revoked |
| POST | `/auth/password/reset/` | `email` | 200 (same answer for any email) |
| POST | `/auth/password/reset/confirm/` | `uid, token, password` | login response |

**Login response:** `{"access": "<jwt>", "user": Me}` plus `Set-Cookie: ic_refresh=…; HttpOnly; Secure; Path=/api/v1/auth/`.

### Signed-in user

| Method | Path | Notes |
|---|---|---|
| GET/PATCH | `/me/` | `Me`: id, email, phone, full_name, role, is_admin, email_verified, phone_verified, has_password, unread_notifications, profile summary. PATCH: `full_name, email_notifications` |
| POST | `/me/role/` | `role, full_name, company_name?` (once, for Google/phone sign-ups) |
| POST | `/me/password/` | `current_password?` (required if one is set), `new_password` |
| POST | `/me/phone/request/`, `/me/phone/verify/` | Link a mobile number by OTP |
| POST | `/me/deactivate/` | `{"confirm": "DELETE"}` |

## Internships

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/internships/` | public | Search. Params: `q, category (slug), company, location, skills, internship_type, duration, city (id), state, near (city id), distance (km), paid (paid\|unpaid), stipend_min, work_mode (repeatable), qualification, experience, deadline_within, sort (relevance\|latest\|stipend\|distance\|deadline)`. Results include `distance_km` and `saved`, and the response includes `near`. |
| GET | `/internships/{id}/` | public (live) / owner / admin | Includes `skills, perks_list, is_owner, saved, application, similar` |
| POST | `/internships/{id}/save/` | student | Toggle → `{"saved": bool}` |
| POST | `/internships/{id}/report/` | signed in | `reason, description`. Three open reports auto-flag the listing. |
| GET/POST | `/company/internships/` | company | List own (`?status=`), create (`publish: true` publishes if verified) |
| GET/PATCH/DELETE | `/company/internships/{id}/` | company owner | Delete only without applications |
| POST | `/company/internships/{id}/publish\|unpublish\|close/` | company owner | |

## Students

| Method | Path | Notes |
|---|---|---|
| GET/PATCH | `/student/profile/` | Details, skills (names), preferences (`preferred_categories` ids, `preferred_city`, `search_radius_km`, `preferred_work_modes`, `preferred_duration_months`, `paid_preference`, `expected_stipend`, `available_from`), `completion` |
| POST/DELETE | `/student/profile/photo/` | multipart `photo` |
| CRUD | `/student/educations/`, `/student/experiences/`, `/student/projects/`, `/student/certifications/` | |
| GET/POST | `/student/resumes/` | multipart `title, file, is_default`. PDF/DOC/DOCX up to 4 MB, at most 5 per student |
| DELETE | `/student/resumes/{id}/` | Not allowed if attached to an application |
| POST | `/student/resumes/{id}/default/` | |
| GET | `/resumes/{id}/download/?inline=1` | Owner, a company the student applied to, or admin |
| GET | `/student/dashboard/` | Counts, recent applications, upcoming interviews, recommendations |
| GET | `/student/saved/` | |

## Applications

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/applications/?status=active\|<status>` | student | Own applications |
| POST | `/applications/` | student | `internship, resume, cover_letter?, availability?` |
| GET | `/applications/{id}/` | student | With `history`, `interviews`, `pipeline` |
| POST | `/applications/{id}/withdraw/` | student | |
| GET | `/company/applications/?internship=&status=&q=&export=csv` | company | `export=csv` returns a file |
| GET | `/company/applications/{id}/` | company | Full student profile, history, interviews. Opening it moves *applied* to *under review*. |
| POST | `/company/applications/{id}/status/` | company | `status, note?`. Allowed transitions are in `allowed_statuses`. |
| PATCH | `/company/applications/{id}/notes/` | company | `company_notes` |
| POST | `/company/applications/{id}/message/` | company | `subject, message`. In-app plus email notification to the student. |

## Interviews

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/interviews/?scope=upcoming\|past` | student | |
| POST | `/interviews/{id}/respond/` | student | `response (accept\|reschedule\|decline), note?` (note required for reschedule) |
| GET/POST | `/company/interviews/` | company | POST: `application, round_name, scheduled_at (ISO 8601), duration_minutes, mode (video\|phone\|in_person), meeting_link?, location?, instructions?` |
| GET/PATCH | `/company/interviews/{id}/` | company | PATCH reschedules (resets the student response) |
| POST | `/company/interviews/{id}/cancel/`, `/complete/` (`feedback`) | company | |
| GET | `/interviews/{id}/calendar.ics` | student / company | iCalendar file |

## Companies (public)

| Method | Path | Notes |
|---|---|---|
| GET | `/companies/{slug}/` | Profile, live listings, reviews, `average_rating`, `can_review` |
| POST | `/companies/{slug}/reviews/` | Students who applied, once: `rating, title, body` |
| POST | `/companies/{slug}/report/` | `reason, description` |

### Company account

| Method | Path | Notes |
|---|---|---|
| GET/PATCH | `/company/profile/` | Name can't change once verified |
| POST/DELETE | `/company/profile/logo/` | multipart `logo` |
| GET/POST | `/company/verifications/` | multipart `legal_name, document_type, gstin?, cin?, official_email, document` |
| GET | `/company/dashboard/` | |

## Notifications

| Method | Path | Notes |
|---|---|---|
| GET | `/notifications/?unread=1&kind=` | Response includes `unread` |
| POST | `/notifications/{id}/read/`, `/notifications/read_all/` | |
| DELETE | `/notifications/{id}/` | |

## Admin (`is_staff` or role `admin`)

`GET /admin/stats/` · `GET /admin/users/?q=&role=&state=` · `POST /admin/users/{id}/toggle/` ·
`GET /admin/verifications/?status=` · `GET|POST /admin/verifications/{id}/` (`decision: approve|reject, notes`) ·
`GET /admin/verifications/{id}/document/` · `GET /admin/companies/?q=&filter=reported|unverified|suspended` ·
`POST /admin/companies/{id}/suspend/` (toggle) · `GET|POST|PATCH /admin/categories/` ·
`GET /admin/listings/?moderation=&q=` · `POST /admin/listings/{id}/moderate/` (`action: approve|flag|remove, notes`) ·
`GET /admin/applications/` · `GET /admin/reports/?status=&target=` · `POST /admin/reports/{id}/resolve/` (`action: resolve|dismiss`) ·
`GET /admin/audit-logs/?action=&q=`

## Jobs, offices and the map (v2)

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/internships/?kind=internship\|job` | public | Same search as before; `kind` filters opportunity type. Jobs also accept `salary_min` (annual INR). |
| POST/PATCH | `/company/internships/` | company | Body takes `kind` (`internship` or `job`, fixed after creation), `branch` (one of your offices), and `salary_min`/`salary_max` (annual CTC, jobs only). |
| GET | `/company/internships/?kind=job` | company | Manage jobs and internships separately. |
| GET | `/company/applications/?kind=job` | company | Track applicants per opportunity type. |
| GET/POST | `/company/branches/` | company | Office list or create one (`name`, `address`, `city`, `latitude`, `longitude` inside India). |
| PATCH/DELETE | `/company/branches/<id>/` | company | Editing an office moves its on-site listings to the new city. |
| GET | `/companies/map/?q=&category=&hiring=1&kind=` | public | Verified companies with location, rating, `internships_count`, `jobs_count`, branches and top listings. |
| GET | `/places/map/?bbox=w,s,e,n` | public | Real offices from OpenStreetMap that aren't on InternConnect yet (zoomed-in viewport only). |
| GET / POST | `/places/<id>/`, `/places/<id>/claim/` | public / company | Place detail and claim request. |
| GET/POST | `/admin/place-claims/`, `/admin/place-claims/<id>/` | admin | Review claims (`decision`: approve/reject, `notes`). |
| GET | `/geo/search/?q=` | public | Address/area search (Photon, cached, throttled). |
| GET | `/geo/route/?from=lat,lng&to=lat,lng&mode=car\|bike\|foot` | public | Route geometry, distance, duration and turn-by-turn steps (OSRM, cached, throttled). |
