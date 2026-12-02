# Database schema (PostgreSQL)

All models carry `created_at` / `updated_at` (`core.TimeStampedModel`). Business entities use **UUID primary keys** so IDs in URLs can't be enumerated. Reference tables (City, Category, Skill) and logs use integer keys.

```mermaid
erDiagram
    User ||--o| StudentProfile : "has (student)"
    User ||--o| CompanyProfile : "has (company)"
    StudentProfile ||--o{ Resume : uploads
    StudentProfile ||--o{ Education : ""
    StudentProfile ||--o{ SavedInternship : saves
    CompanyProfile ||--o{ CompanyBranch : "offices"
    CompanyProfile ||--o{ CompanyPhoto : gallery
    CompanyProfile ||--o{ CompanyVerification : "documents"
    CompanyProfile ||--o{ Internship : "publishes (internship | job)"
    CompanyBranch ||--o{ Internship : "primary office"
    Internship }o--o{ CompanyBranch : "locations (also hiring at)"
    Internship }o--|| Category : field
    Internship }o--o| City : city
    Internship }o--o{ Skill : requires
    Internship ||--o{ SavedInternship : ""
    Internship ||--o{ Application : receives
    StudentProfile ||--o{ Application : submits
    Application }o--|| Resume : "uses (PROTECT)"
    Application }o--o| CompanyBranch : "chosen office"
    Application ||--o{ ApplicationStatusHistory : history
    Application ||--o{ Interview : rounds
    CompanyProfile ||--o{ Review : "reviewed in"
    StudentProfile ||--o{ Review : writes
    Review ||--o| ReviewResponse : "company reply"
    Review ||--o{ ReviewReport : reports
    Review ||--o{ ReviewVote : "helpful votes"
    CompanyPlace }o--o| CompanyProfile : "claimed by"
    CompanyPlace ||--o{ PlaceClaim : claims
    User ||--o{ Notification : receives
    User ||--o{ AuditLog : "acts in"
    User ||--o{ Report : files
```

Plain-text summary:

```
User 1─1 StudentProfile 1─* Education / Experience / Project / Certification / Resume
  │            └─1─* SavedInternship *─1 Internship
  └─1─1 CompanyProfile 1─* CompanyBranch (offices)   1─* CompanyPhoto   1─* CompanyVerification
               │ 1─* Internship (kind = internship | job) *─1 Category, *─1 City, *─* Skill,
               │        *─1 CompanyBranch (primary office), *─* CompanyBranch (other locations)
               │ 1─* Review 1─1 ReviewResponse, 1─* ReviewReport, 1─* ReviewVote
Application  *─1 StudentProfile, *─1 Internship, *─1 Resume (PROTECT), *─1 CompanyBranch (chosen office)
   1─* ApplicationStatusHistory   1─* Interview
CompanyPlace (OpenStreetMap office, not on InternConnect) 1─* PlaceClaim
Notification *─1 User · Report *─1 User · AuditLog *─1 User · PhoneOTP
```

### How the spec's entities map to these models

| Spec entity | Model |
|---|---|
| CompanyLocation / CompanyBranch | `CompanyProfile` (headquarters pin) + `CompanyBranch` (other offices) |
| CompanyGallery | `CompanyPhoto` (+ `CompanyProfile.cover_image`) |
| CompanyReview / CompanyRating | `Review` (overall + 6 category ratings), aggregated by `companies.reviews.summary()` |
| ReviewResponse / ReviewReport | `ReviewResponse`, `ReviewReport` |
| Internship / Job | `Internship` with `kind = internship \| job` (one table, shared search, applications and moderation) |
| OpportunityLocation | `Internship.branch` (primary office) + `Internship.locations` (other offices); remote roles have none |
| SavedOpportunity | `SavedInternship` (internships and jobs) |
| AdminAuditLog | `core.AuditLog` |

### Geographic search (PostGIS)

Locations are stored as `latitude` / `longitude` decimals on `City`, `CompanyProfile`, `CompanyBranch` and `CompanyPlace`. Migration `core.0004_postgis` enables the PostGIS extension and adds a **GiST expression index** on `ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography` for each of those tables. `core/spatial.py` builds exactly that expression in ORM queries (`DWithin`, `InEnvelope`, `DistanceKm`), so radius and viewport filters are index scans. No GeoDjango/GDAL needed.

## Tables

| Model | Key fields | Constraints and indexes |
|---|---|---|
| `accounts.User` | uuid, email, phone, phone_verified, email_verified, google_sub, full_name, role, is_active, is_staff, email_notifications | unique email, phone and google_sub (all nullable), index (role, is_active) |
| `token_blacklist.*` | SimpleJWT outstanding/blacklisted refresh tokens | rotation + logout revocation |
| `accounts.PhoneOTP` | phone, code_hash (HMAC-SHA256), attempts, expires_at, consumed_at, ip | index (phone, created_at) |
| `core.City` | name, state, latitude, longitude | unique (name, state). 81 seeded cities |
| `core.Report` | reporter, target_type, company / internship, reason, status, resolution | check: target matches target_type. Index (status, target_type) |
| `core.AuditLog` | actor, action, target_type/id/repr, metadata (JSONB), ip | index (target_type, target_id), action, created_at |
| `internships.Category` | name, slug, icon, order, is_active | unique name and slug. 18 seeded academic fields |
| `internships.Skill` | name, slug | unique name and slug |
| `internships.Internship` | kind (internship/job), company, branch, locations (M2M branches), title, department, category, description, responsibilities, requirements, perks, learning_outcomes, working_hours, questions (JSON, ≤5), show_recruiter, skills, city, work_mode, type (full-time, part-time, contract, temporary, freelance, apprenticeship), is_paid, stipend_min/max, salary_min/max, duration, openings, qualification, experience, start_date, deadline, status (draft/published/paused/closed), moderation, published_at, views, **search_vector** | **GIN index on search_vector**, index (status, moderation, deadline), index stipend_max, index (company, status), check stipend_max ≥ stipend_min |
| `internships.SavedInternship` | student, internship | unique (student, internship) |
| `students.StudentProfile` | user (1-1), photo, headline, bio, dob, gender, city, links, skills, preferred_categories, preferred_city, search_radius_km, preferred_work_modes (array), preferred_duration, paid_preference, expected_stipend, available_from | |
| `students.Education` | level, institution, degree, field, start/end year, grade, is_current | check end_year ≥ start_year |
| `students.Experience` / `Project` / `Certification` | | |
| `students.Resume` | file (private storage), original_filename, content_type, size, is_default | partial unique: one default per student |
| `companies.CompanyProfile` | user (1-1), name, slug, logo, cover_image, tagline, description, specialization, industry, website, size, founded, city, address, latitude/longitude, contacts (private), public_email/phone, social links, is_verified, is_suspended | unique slug, indexes on is_verified and is_suspended |
| `companies.CompanyVerification` | legal_name, gstin, cin, document_type, document (private), official_email, status, reviewer, notes | partial unique: one *pending* request per company. GSTIN/CIN format validators |
| `companies.Review` | company, student, rating 1–5, six category ratings, title, body, association (applied/interviewed/selected), is_visible, helpful_count, edited_at | unique (company, student), check rating range |
| `companies.CompanyBranch` | company, name, address, city, latitude, longitude | unique (company, name), **GiST geography index** |
| `companies.CompanyPlace` | OSM type/id, name, kind, category, city, address, website, latitude, longitude, claimed_by, is_hidden | unique (osm_type, osm_id), **GiST geography index** |
| `applications.Application` | student, internship, resume, branch (chosen office), answers (JSON), cover_letter, availability, status, company_notes, status_changed_at | unique (student, internship), index (internship, status) |
| `applications.ApplicationStatusHistory` | application, from_status, to_status, changed_by, note | |
| `interviews.Interview` | application, round, scheduled_at, duration, mode, link/location, instructions, status, student_response, student_note, feedback | index (status, scheduled_at) |
| `notifications.Notification` | recipient, sender, kind, title, message, link, is_read | index (recipient, is_read, -created_at) |

## Migrations

Migrations are in each app's `migrations/` folder. Two data migrations seed reference data:

- `core/0003_seed_reference_data`: Indian cities with coordinates, and the Site record.
- `internships/0003_seed_taxonomy`: academic fields and starter skills.

Admins can add or edit categories at `/staff/categories/`. Skills are created automatically as companies and students type them. Cities can be added through `/django-admin/core/city/`.

```bash
python manage.py migrate            # apply
python manage.py makemigrations     # after model changes
python manage.py showmigrations
```

## Maintenance

- Run `python manage.py close_expired_internships` daily. The Docker `cron` service already does this.
- `PhoneOTP` rows can be pruned periodically, for example with `PhoneOTP.objects.filter(created_at__lt=now-7d).delete()`.
- Back up PostgreSQL and the S3/R2 bucket.
- Optionally prune old refresh tokens: `python manage.py flushexpiredtokens` (SimpleJWT).
