"""
End-to-end browser test of InternConnect: React frontend + Django API + PostgreSQL.

Drives a real Chromium through the complete recruitment journey. Nothing is mocked:
emails are read from Django's file email backend and the SMS code from the backend
log (ConsoleSMSBackend, which only runs with DEBUG=True).

Usage:
  E2E_BASE=http://127.0.0.1:5173 E2E_MAILDIR=backend/sent_emails E2E_API_LOG=/tmp/api.log \
  E2E_ADMIN_EMAIL=... E2E_ADMIN_PASSWORD=... python e2e/test_e2e.py
"""
import glob
import json
import os
import re
import struct
import sys
import time
import uuid
import zlib
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("E2E_BASE", "http://127.0.0.1:5173")
MAILDIR = Path(os.environ.get("E2E_MAILDIR", "backend/sent_emails"))
API_LOG = Path(os.environ.get("E2E_API_LOG", "/tmp/api.log"))
ADMIN_EMAIL = os.environ.get("E2E_ADMIN_EMAIL", "admin@internconnect.local")
ADMIN_PASSWORD = os.environ.get("E2E_ADMIN_PASSWORD", "Admin-pass-2026!")
SHOTS = Path(os.environ.get("E2E_SHOTS", "/tmp/e2e-shots"))
CHROME = os.environ.get("E2E_CHROME")  # optional path to a system Chrome; default: Playwright Chromium
RUN = uuid.uuid4().hex[:6]
PASSWORD = "Intern-Connect-2026!"
COMPANY_EMAIL = f"hr.{RUN}@nimbuslabs.in"
COMPANY_NAME = f"Nimbus Labs {RUN}"
STUDENT_PHONE = f"98{int(RUN, 16) % 100000000:08d}"
LISTING = f"Data Analyst Intern {RUN}"

PDF = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
       b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")

steps = []
console_errors = []


def png(w=64, h=64, rgb=(11, 29, 58)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


PAGES = []


def step(name):
    def deco(fn):
        def run(*a, **k):
            t = time.time()
            try:
                fn(*a, **k)
            except Exception:
                print(f"  ✗ {name}")
                for i, pg in enumerate(PAGES):
                    try:
                        shot(pg, f"FAIL-{i}", full=False)
                        print(f"    page {i}: {pg.url}\n    " + pg.locator("main").inner_text()[:600].replace("\n", " | "))
                    except Exception:
                        pass
                raise
            steps.append((name, time.time() - t))
            print(f"  ✓ {name} ({time.time() - t:.1f}s)")
        return run
    return deco


def latest_mail_link(to, pattern, since):
    deadline = time.time() + 15
    while time.time() < deadline:
        for f in sorted(glob.glob(str(MAILDIR / "*.log")), key=os.path.getmtime, reverse=True):
            if os.path.getmtime(f) < since:
                continue
            body = Path(f).read_text(errors="ignore")
            if to in body:
                m = re.search(pattern, body)
                if m:
                    return m.group(0)
        time.sleep(0.5)
    raise AssertionError(f"No email to {to} matching {pattern}")


def latest_otp(phone_e164):
    deadline = time.time() + 15
    while time.time() < deadline:
        codes = re.findall(rf"\[DEV SMS\] to {re.escape(phone_e164)}: (\d{{6}})", API_LOG.read_text(errors="ignore"))
        if codes:
            return codes[-1]
        time.sleep(0.5)
    raise AssertionError("OTP not found in API log")


OFFLINE_STYLE = json.dumps({"version": 8, "sources": {}, "layers": [
    {"id": "bg", "type": "background", "paint": {"background-color": "#e8ecf1"}}]})


def pick_place(scope, label, text, choice):
    """Type into a place picker and choose the suggestion whose text starts with `choice`."""
    box = scope.get_by_role("combobox", name=label)
    box.fill(text)
    # The suggestion list is rendered in a portal at the end of <body>, not inside `scope`.
    box.page.locator(".place-pop .place-suggest button", has_text=choice).first.click()
    expect(box).to_have_value(re.compile(re.escape(choice)))


def new_page(browser, mobile=False, geolocation=None):
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844} if mobile else {"width": 1366, "height": 900},
        device_scale_factor=2 if mobile else 1, is_mobile=mobile,
        **({"geolocation": geolocation, "permissions": ["geolocation"]} if geolocation else {}),
    )
    # Serve a tiny offline map style so map behaviour (camera moves, pin drops) doesn't depend on
    # the public tile CDN being reachable from the test runner.
    ctx.route("https://tiles.openfreemap.org/**", lambda r: r.fulfill(status=200, content_type="application/json", body=OFFLINE_STYLE))
    page = ctx.new_page()
    page.set_default_timeout(15000)
    PAGES.append(page)
    page.on("console", lambda m: console_errors.append(f"{page.url}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(f"{page.url}: PAGEERROR {e}"))
    return ctx, page


def shot(page, name, full=True):
    SHOTS.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=full)
    except Exception:
        page.screenshot(path=str(SHOTS / f"{name}.png"))


def login(page, email, password):
    page.goto(f"{BASE}/login")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Sign in", exact=True).click()


def logout(page):
    page.get_by_role("button", name="Account menu").click()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("link", name="Sign in")).to_be_visible()


def toast(page, text):
    expect(page.locator(".toast-stack")).to_contain_text(text)


def main():
    tmp = Path("/tmp/e2e-files")
    tmp.mkdir(exist_ok=True)
    (tmp / "resume.pdf").write_bytes(PDF)
    (tmp / "gst.pdf").write_bytes(PDF)
    (tmp / "logo.png").write_bytes(png())
    (tmp / "fake.pdf").write_bytes(b"MZ\x90\x00 not a pdf")

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME or None, args=["--no-sandbox"])
        cctx, c = new_page(browser)      # company
        sctx, s = new_page(browser)      # student

        @step("Public homepage and search render from the API")
        def _():
            c.goto(BASE)
            expect(c.get_by_role("heading", name=re.compile("Your first step"))).to_be_visible()
            expect(c.locator(".category-tile").first).to_be_visible()
            shot(c, "01-home")
            c.goto(f"{BASE}/internships")
            expect(c.get_by_text(re.compile(r"internships? found"))).to_be_visible()
        _()

        @step("Company signs up with email and is told to verify")
        def _():
            since = time.time() - 1
            c.goto(f"{BASE}/signup?role=company")
            c.get_by_label("Full name").fill("Meera Iyer")
            c.get_by_label("Company name").fill(COMPANY_NAME)
            c.get_by_label("Email").fill(COMPANY_EMAIL)
            c.get_by_label("Password").fill(PASSWORD)
            shot(c, "02-signup", full=False)
            c.get_by_role("button", name="Create account").click()
            expect(c.get_by_role("heading", name="Check your inbox")).to_be_visible()
            # login blocked until verified
            login(c, COMPANY_EMAIL, PASSWORD)
            expect(c.get_by_text("Please verify your email address first")).to_be_visible()
            link = latest_mail_link(COMPANY_EMAIL, r"http://[^\s]+/verify-email\?token=\S+", since)
            c.goto(link)
            expect(c).to_have_url(re.compile("/company/dashboard"))
            expect(c.get_by_role("heading", name=re.compile(COMPANY_NAME))).to_be_visible()
        _()

        @step("Session survives a full page reload (httpOnly refresh cookie)")
        def _():
            c.reload()
            expect(c.get_by_role("heading", name=re.compile(COMPANY_NAME))).to_be_visible()
        _()

        @step("Company completes profile and uploads a logo")
        def _():
            c.goto(f"{BASE}/company/profile")
            c.get_by_label("Tagline").fill("Analytics for Bharat's small businesses")
            c.get_by_label("About the company").fill("We build data tools for MSMEs across India.")
            pick_place(c, "Headquarters city / town", "Bengal", "Bengaluru")
            c.get_by_label("Website").fill("https://nimbuslabs.in")
            c.get_by_role("button", name="Save profile").click()
            toast(c, "Company profile updated")
            c.get_by_label("Upload logo").set_input_files(str(tmp / "logo.png"))
            toast(c, "Logo updated")
            expect(c.locator(".logo-box img").first).to_be_visible()
        _()

        @step("Unverified company: listing is saved as draft")
        def _():
            c.goto(f"{BASE}/company/internships/new")
            c.get_by_label("Title").fill(LISTING)
            c.get_by_label("Category").select_option(label="Computer Science & IT")
            c.get_by_label("Description").fill("Analyse real business data and build dashboards with our analytics team.")
            c.get_by_label("Responsibilities").fill("Clean datasets\nBuild Power BI dashboards")
            c.get_by_label("Required skills").fill("Excel, SQL, Power BI")
            c.get_by_label("Duration (months)").fill("3")
            pick_place(c, "City, town or village", "Bengal", "Bengaluru")
            c.get_by_label("Application deadline").fill(time.strftime("%Y-%m-%d", time.localtime(time.time() + 20 * 86400)))
            c.get_by_label("Maximum stipend (₹/month)").fill("15000")
            c.get_by_label("Minimum stipend (₹/month)").fill("12000")
            shot(c, "03-listing-form")
            c.get_by_role("button", name=re.compile("Save \\(publish after verification\\)")).click()
            toast(c, "Saved as draft")
            expect(c.get_by_role("row", name=re.compile(LISTING))).to_contain_text("draft")
        _()

        @step("Company submits verification documents")
        def _():
            c.goto(f"{BASE}/company/verification")
            c.get_by_label("Registered legal name").fill(f"Nimbus Labs Private Limited {RUN}")
            c.get_by_label("Document type").select_option(label="GST registration certificate")
            c.get_by_label("GSTIN").fill("29AAPFU0939F1ZV")
            c.get_by_label("Official email").fill("hr@gmail.com")
            c.locator("#ver-doc").set_input_files(str(tmp / "gst.pdf"))
            c.get_by_role("button", name="Submit for verification").click()
            expect(c.get_by_text("Use an email address on your company's own domain.")).to_be_visible()
            c.get_by_label("Official email").fill(COMPANY_EMAIL)
            c.get_by_role("button", name="Submit for verification").click()
            expect(c.get_by_text("Under review.")).to_be_visible()
        _()

        @step("Admin approves the company in the staff console")
        def _():
            actx, a = new_page(browser)
            login(a, ADMIN_EMAIL, ADMIN_PASSWORD)
            expect(a).to_have_url(re.compile("/staff$"))
            expect(a.get_by_role("heading", name="Platform overview")).to_be_visible()
            shot(a, "04-admin-overview")
            a.goto(f"{BASE}/staff/verifications")
            a.get_by_role("link", name=re.compile(COMPANY_NAME)).click()
            with a.expect_download() as dl:
                a.get_by_role("button", name="Download").click()
            assert dl.value.path().read_bytes().startswith(b"%PDF"), "verification document download"
            a.get_by_role("button", name="Approve").click()
            toast(a, "Verification approved")
            for path in ["/staff/users", "/staff/companies", "/staff/listings?moderation=all", "/staff/applications",
                         "/staff/reports", "/staff/categories", "/staff/audit-logs"]:
                a.goto(BASE + path)
                expect(a.locator("h1")).to_be_visible()
            expect(a.locator("td code", has_text="admin.verification_approved").first).to_be_visible()
            actx.close()
        _()

        @step("Verified company publishes the listing")
        def _():
            c.goto(f"{BASE}/company/internships")
            c.get_by_role("row", name=re.compile(LISTING)).get_by_role("button", name="Publish").click()
            toast(c, "Listing published")
            expect(c.get_by_role("row", name=re.compile(LISTING))).to_contain_text("Live")
        _()

        @step("Student signs up with mobile OTP and chooses a role")
        def _():
            s.goto(f"{BASE}/phone")
            s.get_by_label("Mobile number").fill(STUDENT_PHONE)
            s.get_by_role("button", name="Send code").click()
            expect(s.get_by_role("heading", name="Enter verification code")).to_be_visible()
            s.get_by_label("6-digit code").fill("000000" if latest_otp("+91" + STUDENT_PHONE) != "000000" else "111111")
            s.get_by_role("button", name="Verify").click()
            expect(s.get_by_text(re.compile("Incorrect code"))).to_be_visible()
            s.get_by_label("6-digit code").fill(latest_otp("+91" + STUDENT_PHONE))
            s.get_by_role("button", name="Verify").click()
            expect(s).to_have_url(re.compile("/onboarding"))
            s.get_by_label("Full name").fill("Priya Sharma")
            s.get_by_role("button", name="Continue").click()
            expect(s).to_have_url(re.compile("/student/profile"))
        _()

        @step("Student fills profile, education and preferences")
        def _():
            s.get_by_label("Headline").fill("Final-year B.Com student who loves data")
            pick_place(s, "Current city, town or village", "Mumb", "Mumbai")
            s.get_by_label("Skills").fill("Excel, SQL")
            s.get_by_role("button", name="Save details").click()
            toast(s, "Profile updated")
            s.locator(".card-header").filter(has_text=re.compile(r"^Education")).get_by_role("button", name="Add").click()
            s.get_by_label("Level").select_option(label="Undergraduate")
            s.get_by_label("Institution").fill("University of Mumbai")
            s.get_by_label("Degree").fill("B.Com")
            s.get_by_label("Start year").fill("2023")
            s.get_by_label("End year (expected)").fill("2026")
            s.get_by_role("button", name="Save", exact=True).click()
            expect(s.get_by_text("University of Mumbai")).to_be_visible()
            s.goto(f"{BASE}/student/preferences")
            s.get_by_label("Computer Science & IT").check()
            pick_place(s, "Preferred city or town", "Mumb", "Mumbai")
            s.get_by_role("button", name="Save preferences").click()
            expect(s).to_have_url(re.compile("/student/dashboard"))
            shot(s, "05-student-dashboard")
        _()

        @step("Student searches with filters and opens the listing")
        def _():
            s.goto(f"{BASE}/internships?q=analy&near={''}")
            s.get_by_label("Keyword").fill(f"analyst {RUN}")
            s.get_by_role("button", name="Search").click()
            expect(s).to_have_url(re.compile(RUN))
            expect(s.get_by_text(re.compile(r"^1 internship found"))).to_be_visible()
            expect(s.get_by_role("link", name=LISTING)).to_be_visible()
            pick_place(s, "Distance from", "Mumb", "Mumbai")
            s.get_by_label("Distance", exact=True).select_option(label="Within 50 km")
            s.get_by_role("button", name="Apply filters").click()
            expect(s.get_by_text("No internships match these filters")).to_be_visible()  # Bengaluru is ~845 km away
            s.goto(f"{BASE}/internships?q=analyst+{RUN}&sort=distance")
            expect(s.get_by_text(re.compile(r"Bengaluru, Karnataka · \d+ km"))).to_be_visible()
            shot(s, "06-search")
            s.get_by_role("button", name="Save internship").first.click()
            s.get_by_role("link", name=LISTING).click()
            expect(s.get_by_role("heading", name=LISTING)).to_be_visible()
            expect(s.get_by_role("link", name="Power BI", exact=True)).to_be_visible()
            shot(s, "07-detail")
        _()

        @step("Apply: no resume -> upload (fake rejected, real PDF accepted) -> submit")
        def _():
            s.get_by_role("link", name="Apply now").click()
            expect(s).to_have_url(re.compile("/student/resumes"))
            s.locator("#resume-file").set_input_files(str(tmp / "fake.pdf"))
            s.get_by_role("button", name="Upload").click()
            expect(s.get_by_text(re.compile("Unsupported file type"))).to_be_visible()
            s.locator("#resume-file").set_input_files(str(tmp / "resume.pdf"))
            s.get_by_role("button", name="Upload").click()
            expect(s).to_have_url(re.compile("/apply$"))
            s.get_by_label("Cover letter").fill("I've built Excel dashboards for my college fest and would love to learn from your team.")
            s.get_by_label("When can you join?").fill("Immediately")
            s.get_by_label(re.compile("I confirm")).check()
            s.get_by_role("button", name="Submit application").click()
            expect(s).to_have_url(re.compile(r"/applications/[0-9a-f-]+$"))
            expect(s.locator(".badge").first).to_have_text("Applied")
        _()

        @step("Company sees the applicant, downloads resume, schedules an interview")
        def _():
            c.goto(f"{BASE}/notifications")
            expect(c.get_by_text(f"New applicant for {LISTING}")).to_be_visible()
            c.get_by_text(f"New applicant for {LISTING}").click()
            expect(c.get_by_role("heading", name="Priya Sharma")).to_be_visible()
            expect(c.locator(".badge").first).to_have_text("Under review")
            with c.expect_download() as dl:
                c.get_by_role("button", name="Resume").click()
            assert dl.value.path().read_bytes() == PDF, "resume download matches upload"
            when = time.strftime("%Y-%m-%dT11:00", time.localtime(time.time() + 3 * 86400))
            c.get_by_label("Date & time (IST)").fill(when)
            c.get_by_role("button", name="Send invitation").click()
            expect(c.get_by_text("Add the video meeting link.")).to_be_visible()
            c.get_by_label("Meeting link").fill("https://meet.google.com/abc-defg-hij")
            c.get_by_role("button", name="Send invitation").click()
            toast(c, "Interview scheduled")
            expect(c.locator(".badge").first).to_have_text("Interview scheduled")
            shot(c, "08-applicant")
        _()

        @step("Student confirms the interview and downloads the calendar file")
        def _():
            s.goto(f"{BASE}/interviews")
            expect(s.get_by_text("Awaiting your response")).to_be_visible()
            s.get_by_role("button", name="Send response").click()
            toast(s, "Response sent")
            expect(s.get_by_text("Confirmed")).to_be_visible()
            with s.expect_download() as dl:
                s.get_by_role("button", name="Add to calendar").click()
            assert b"BEGIN:VCALENDAR" in dl.value.path().read_bytes()
        _()

        @step("Company selects the candidate; student sees the result")
        def _():
            c.reload()
            c.get_by_label("New status").select_option(label="Selected")
            c.get_by_label("Message to the student (optional)").fill("Welcome aboard!")
            c.get_by_role("button", name="Update & notify candidate").click()
            toast(c, "Status updated")
            expect(c.locator(".badge").first).to_have_text("Selected")
            s.goto(f"{BASE}/applications")
            s.get_by_role("link", name=re.compile(LISTING)).click()
            expect(s.locator(".badge").first).to_have_text("Selected")
            expect(s.get_by_text("“Welcome aboard!”")).to_be_visible()
            shot(s, "09-application-selected")
            s.goto(f"{BASE}/notifications")
            expect(s.get_by_text(re.compile("Selected"))).to_be_visible()
        _()

        @step("Student reviews the company; company exports CSV")
        def _():
            s.goto(f"{BASE}/internships?q=analyst+{RUN}")
            s.get_by_role("link", name=LISTING).click()
            s.get_by_role("link", name=COMPANY_NAME).first.click()
            s.get_by_role("navigation", name="Company sections").get_by_role("button", name=re.compile("Reviews")).click()
            s.get_by_role("button", name="Write a review").click()
            s.get_by_role("radiogroup", name="Overall rating").get_by_role("radio", name="5 stars").click()
            s.get_by_role("radiogroup", name="Mentorship & guidance").get_by_role("radio", name="4 stars").click()
            s.get_by_label("Title").fill("Great mentors")
            s.get_by_label("Your experience").fill("Clear process and quick responses.")
            s.get_by_role("button", name="Post review").click()
            expect(s.get_by_text("Great mentors")).to_be_visible()
            expect(s.locator(".assoc-selected").first).to_contain_text("Selected")
            c.goto(f"{BASE}/companies/{s.url.split('?')[0].rstrip('/').split('/')[-1]}?tab=reviews")
            c.get_by_role("button", name="Reply publicly").click()
            c.get_by_label("Reply").fill("Thank you Priya - it was great having you!")
            c.get_by_role("button", name="Post reply").click()
            expect(c.locator(".review-response")).to_contain_text("great having you")
            c.goto(f"{BASE}/company/applications")
            with c.expect_download() as dl:
                c.get_by_role("button", name="Export CSV").click()
            assert "Priya Sharma" in dl.value.path().read_text()
        _()

        @step("Company adds an office, posts a job there; student applies from /jobs")
        def _():
            job = f"Junior Business Analyst {RUN}"
            c.goto(f"{BASE}/company/profile")
            c.get_by_role("button", name="Add office").click()
            c.get_by_label("Office name").fill("Andheri office")
            pick_place(c.locator("#offices"), "City, town or village", "Mumb", "Mumbai")
            c.locator("#offices").get_by_label("Address").fill("Andheri East, Mumbai 400069")
            c.wait_for_timeout(1200)  # the pin map glides to the chosen city first
            c.locator("#offices .pin-picker").click(position={"x": 200, "y": 150})
            c.get_by_role("button", name="Add office", exact=True).last.click()
            toast(c, "Office added")
            c.goto(f"{BASE}/company/jobs/new")
            c.get_by_label("Title").fill(job)
            c.get_by_label("Category").select_option(label="Commerce")
            c.get_by_label("Description").fill("Full-time analyst role working with our finance team.")
            c.get_by_label("Office").select_option(label="Andheri office (Mumbai)")
            c.get_by_label("Employment type").select_option(label="Full-time")
            c.get_by_label("Minimum salary (₹ LPA)").fill("4")
            c.get_by_label("Maximum salary (₹ LPA)").fill("6")
            c.get_by_label("Application deadline").fill((date.today() + timedelta(days=21)).isoformat())
            c.get_by_role("button", name="Save & publish").click()
            toast(c, "Your job is live")
            expect(c.get_by_role("row", name=re.compile(job))).to_contain_text("₹4 - 6 LPA")
            s.goto(f"{BASE}/jobs?q={RUN}")
            expect(s.get_by_text("1 job found")).to_be_visible()
            s.get_by_role("link", name=job).click()
            expect(s.get_by_text("Job vacancy")).to_be_visible()
            expect(s.get_by_text("Andheri office · Mumbai, Maharashtra").first).to_be_visible()
            s.get_by_role("link", name="Apply now").click()
            s.get_by_label(re.compile("I confirm")).check()
            s.get_by_role("button", name="Submit application").click()
            expect(s).to_have_url(re.compile("/applications/"))
            c.goto(f"{BASE}/company/applications?kind=job")
            expect(c.get_by_role("row", name=re.compile(job))).to_contain_text("Priya Sharma")
        _()

        @step("Student finds nearby jobs (PostGIS radius), browses the company tabs and offices; company pauses the job")
        def _():
            job = f"Junior Business Analyst {RUN}"
            # Exact-point search: Mumbai city centre, 100 km. The job is at the Andheri office.
            s.goto(f"{BASE}/jobs?near_point=19.076,72.877&distance=100&q={RUN}")
            expect(s.get_by_text("1 job found")).to_be_visible()
            expect(s.get_by_text("distances from your location")).to_be_visible()
            s.goto(f"{BASE}/jobs?near_point=28.61,77.21&distance=25&q={RUN}")  # New Delhi: too far
            expect(s.get_by_text("No jobs match these filters")).to_be_visible()
            s.goto(f"{BASE}/jobs?q={RUN}")
            s.get_by_role("link", name=job).click()
            expect(s.get_by_role("heading", name="How to apply")).to_be_visible()
            s.get_by_role("link", name=re.compile(r"\W*View company$")).click()
            nav = s.get_by_role("navigation", name="Company sections")
            nav.get_by_role("button", name=re.compile("Jobs")).click()
            expect(s.get_by_role("link", name=job)).to_be_visible()
            nav.get_by_role("button", name=re.compile("Locations")).click()
            expect(s.get_by_text("Andheri office")).to_be_visible()
            expect(s.get_by_role("link", name=job)).to_be_visible()  # role listed under its office
            nav.get_by_role("button", name=re.compile("Reviews")).click()
            expect(s.get_by_text("Great mentors")).to_be_visible()
            shot(s, "12-company-locations-tab")
            c.goto(f"{BASE}/company/jobs")
            c.get_by_role("row", name=re.compile(job)).get_by_role("button", name="Pause").click()
            toast(c, "Listing paused")
            s.goto(f"{BASE}/jobs?q={RUN}")
            expect(s.get_by_text("No jobs match these filters")).to_be_visible()
            c.get_by_role("row", name=re.compile(job)).get_by_role("button", name="Resume").click()
            toast(c, "Listing is live again")
            c.goto(f"{BASE}/company/analytics")
            expect(c.get_by_role("heading", name="Recruiting analytics")).to_be_visible()
            expect(c.get_by_role("row", name=re.compile(job))).to_be_visible()
        _()

        @step("Password reset by email, then sign in with the new password")
        def _():
            logout(c)
            since = time.time() - 1
            c.goto(f"{BASE}/forgot-password")
            c.get_by_label("Email").fill(COMPANY_EMAIL)
            c.get_by_role("button", name="Send reset link").click()
            expect(c.get_by_text("a reset link is on its way")).to_be_visible()
            link = latest_mail_link(COMPANY_EMAIL, r"http://[^\s]+/reset-password\?uid=\S+", since)
            c.goto(link)
            c.get_by_label("New password").fill("Brand-New-Pass-77")
            c.get_by_label("Confirm password").fill("Brand-New-Pass-77")
            c.get_by_role("button", name=re.compile("Save password")).click()
            expect(c).to_have_url(re.compile("/company/dashboard"))
            logout(c)
            login(c, COMPANY_EMAIL, "Brand-New-Pass-77")
            expect(c).to_have_url(re.compile("/company/dashboard"))
        _()

        @step("Role guards: student cannot open company or admin pages")
        def _():
            s.goto(f"{BASE}/company/dashboard")
            expect(s.get_by_text("Access denied")).to_be_visible()
            s.goto(f"{BASE}/staff")
            expect(s.get_by_text("Access denied")).to_be_visible()
        _()

        @step("Directions: compare routes, share link, live navigation with off-route reroute and arrival (simulated GPS)")
        def _():
            import json as _json
            import urllib.request as _u
            with _u.urlopen(f"{BASE}/api/v1/companies/map/?q={RUN}", timeout=30) as resp:
                found = _json.load(resp)["results"]
            co = next(x for x in found if x["name"] == COMPANY_NAME)
            lat, lng = co["location"]["lat"], co["location"]["lng"]
            start = {"latitude": lat, "longitude": lng - 0.015}  # ~1.5 km west of the office

            def fake_route(a, b, dur, roads):
                coords = [[a[1], a[0]], [b[1], b[0]]]
                return {"distance_m": 1550, "duration_s": dur, "mode": "car", "summary": roads[0], "main_roads": roads,
                        "geometry": {"type": "LineString", "coordinates": coords}, "labels": [],
                        "steps": [{"instruction": f"Head east on {roads[0]}", "distance_m": 1550, "duration_s": dur, "type": "depart",
                                   "modifier": "", "name": roads[0], "location": coords[0]},
                                  {"instruction": "Arrive at your destination", "distance_m": 0, "duration_s": 0, "type": "arrive",
                                   "modifier": "", "name": "", "location": coords[1]}]}
            calls = []

            def handle(route):
                calls.append(route.request.url)
                q = dict(x.split("=", 1) for x in route.request.url.split("?", 1)[1].split("&"))
                fa = [float(v) for v in q["from"].replace("%2C", ",").split(",")]
                best = fake_route(fa, (lat, lng), 300, ["Andheri Kurla Road"])
                alt = fake_route(fa, (lat, lng), 420, ["Western Express Highway"])
                best["labels"], alt["labels"], alt["distance_m"] = ["fastest"], ["shortest"], 1500
                best["alternatives"] = [alt]
                route.fulfill(status=200, content_type="application/json", body=_json.dumps(best))

            nctx, n = new_page(browser, geolocation=start)
            n.route("**/api/v1/geo/route/**", handle)
            n.goto(f"{BASE}/map?company={co['slug']}&dir=1&from={start['latitude']},{start['longitude']}&mode=car")
            cards = n.get_by_role("radiogroup", name="Choose a route")
            expect(cards.get_by_role("radio")).to_have_count(2)
            expect(cards.get_by_text("Fastest")).to_be_visible()
            expect(cards.get_by_text("Shortest")).to_be_visible()
            expect(cards.get_by_text("via Western Express Highway")).to_be_visible()
            cards.get_by_role("radio").nth(1).click()
            expect(cards.get_by_role("radio").nth(1)).to_have_attribute("aria-checked", "true")
            cards.get_by_role("radio").nth(0).click()
            assert "dir=1" in n.url and "mode=car" in n.url and "from=" in n.url  # shareable link
            # Companies along the route: a real PostGIS query on the drawn line. This company only has an
            # approximate (city-centre) location, so it is correctly not counted as "on the route"; the
            # matching case is covered by tests/test_geo_api.py.
            n.get_by_role("button", name="Companies hiring along this route").click()
            along = n.locator(".along-route")
            expect(along.get_by_role("combobox", name="Distance from the route")).to_be_visible()
            expect(along.get_by_text("No verified companies within 1 km of this route.")).to_be_visible()
            shot(n, "13-route-comparison")

            n.get_by_role("button", name="Start navigation").click()
            nav = n.get_by_role("region", name="Navigation")
            expect(nav.get_by_text("to go")).to_be_visible()
            expect(nav.get_by_text("Arrive at your destination")).to_be_visible()  # one straight road: the next manoeuvre is arriving
            nctx.set_geolocation({"latitude": lat, "longitude": lng - 0.007})   # about half way
            expect(nav.get_by_text(re.compile(r"^[6-9]\d\d m$")).first).to_be_visible()  # ~750 m left (was 1.5 km)
            before = len(calls)
            off = {"latitude": lat + 0.006, "longitude": lng - 0.007}            # ~650 m off the road
            nctx.set_geolocation(off)
            n.wait_for_timeout(400)
            nctx.set_geolocation({**off, "latitude": off["latitude"] + 0.0002})
            for _ in range(30):
                if len(calls) > before:
                    break
                n.wait_for_timeout(200)
            assert len(calls) > before, "leaving the route should request a new route"
            assert calls[-1].split("from=")[1].split("&")[0] != calls[0].split("from=")[1].split("&")[0], "reroute starts from the new position"
            nctx.set_geolocation({"latitude": lat, "longitude": lng})              # at the office
            expect(nav.get_by_text("You've arrived")).to_be_visible()
            shot(n, "14-navigation-arrived")
            nav.get_by_role("button", name="Done").click()
            expect(n.get_by_role("button", name="Start navigation")).to_be_visible()
            nctx.close()

            # Location permission denied: a clear message, no tracking.
            dctx, d = new_page(browser)
            dctx.clear_permissions()
            d.route("**/api/v1/geo/route/**", handle)
            d.goto(f"{BASE}/map?company={co['slug']}&dir=1&from={start['latitude']},{start['longitude']}&mode=car")
            d.get_by_role("button", name="Start navigation").click()
            expect(d.get_by_text(re.compile("Location permission was denied"))).to_be_visible()
            dctx.close()
        _()

        @step("Map tools: right-click menu, measuring, layers, dropped-pin link and smart search")
        def _():
            tctx, t = new_page(browser)
            t.goto(f"{BASE}/map")
            canvas = t.locator(".maplibregl-canvas")
            expect(canvas).to_be_visible(timeout=30000)
            t.wait_for_timeout(1500)
            canvas.click(button="right", position={"x": 300, "y": 250})
            t.get_by_role("menuitem", name="Measure distance from here").click()
            canvas.click(position={"x": 500, "y": 250})
            canvas.click(position={"x": 500, "y": 420})
            measure = t.get_by_role("region", name="Measure distance")
            expect(measure).to_contain_text(re.compile(r"\d (m|km)"))
            measure.get_by_role("button", name="Area").click()
            expect(measure).to_contain_text("Area:")
            shot(t, "15-map-measure")
            measure.get_by_role("button", name="Stop measuring").click()
            t.get_by_role("button", name="Layers").click()
            layers = t.get_by_role("dialog", name="Map layers")
            layers.get_by_label("Opportunity heatmap").check()
            expect(layers.get_by_text("Live traffic")).to_be_visible()          # listed as unavailable, never faked
            layers.get_by_role("button", name="Close layers").click()
            t.goto(f"{BASE}/map?at=12.9716,77.5946")                            # shared dropped-pin link
            expect(t.get_by_role("button", name="Directions")).to_be_visible(timeout=30000)
            t.get_by_label("Search the map").fill(f"analyst internships in Bengaluru")
            t.get_by_role("button", name=re.compile("Search internships")).click()
            expect(t).to_have_url(re.compile(r"/internships\?.*q=analyst.*city="))
            tctx.close()
        _()

        @step("Mobile layout renders (home + dashboard)")
        def _():
            mctx, m = new_page(browser, mobile=True)
            m.goto(BASE)
            expect(m.get_by_role("button", name="Toggle navigation")).to_be_visible()
            shot(m, "10-mobile-home")
            m.goto(f"{BASE}/internships")
            m.get_by_role("button", name=re.compile("Filters")).click()
            expect(m.get_by_role("button", name="Apply filters")).to_be_visible()
            shot(m, "11-mobile-search", full=False)
            mctx.close()
        _()

        browser.close()

    print(f"\n{len(steps)} end-to-end steps passed.")
    # Third-party map tiles may be unreachable from CI/sandboxes; the app handles that gracefully.
    map_hosts = ("tiles.openfreemap.org", "arcgisonline.com")
    noise = [e for e in console_errors if "Failed to load resource" not in e and not any(h in e for h in map_hosts)]
    if noise:
        print("Console errors:\n  " + "\n  ".join(noise))
        sys.exit(1)
    print("No browser console errors.")


if __name__ == "__main__":
    main()
