"""Responsive audit: every route x screen width; reports horizontal overflow (and the elements causing it)
and small tap targets, and saves full-page phone screenshots.

Usage:
  AUDIT_BASE=http://127.0.0.1:5173 AUDIT_PASSWORD=... \
  AUDIT_STUDENT=student@example.com AUDIT_COMPANY=hr@example.com AUDIT_ADMIN=admin@example.com \
  python e2e/responsive_audit.py [widths=320,360,414,768,1024,1440] [screenshot_widths=360]
Accounts left empty are skipped. Exit code 1 when any page overflows.
"""
import json
import os
import sys
import urllib.request

from playwright.sync_api import sync_playwright

B = os.environ.get("AUDIT_BASE", "http://127.0.0.1:5173").rstrip("/")
OUT = os.environ.get("AUDIT_SHOTS", "/tmp/responsive-audit/")
os.makedirs(OUT, exist_ok=True)
PW = os.environ.get("AUDIT_PASSWORD", "")
STYLE = json.dumps({"version": 8, "sources": {}, "layers": [{"id": "bg", "type": "background", "paint": {"background-color": "#e8ecf1"}}]})
WIDTHS = [int(w) for w in (sys.argv[1].split(",") if len(sys.argv) > 1 else "320,360,414,768,1024,1440".split(","))]
SHOT = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else {"360"}
def _first(path, key="id"):
    try:
        with urllib.request.urlopen(f"{B}/api/v1{path}", timeout=20) as r:
            rows = json.load(r).get("results", [])
        return rows[0][key] if rows else None
    except Exception:
        return None


IID = _first("/internships/?page_size=1") or "missing"
CSLUG = _first("/companies/map/?limit=1", "slug") or "missing"

ROLES = {
    "public": (None, ["/", "/internships", "/jobs", f"/internships/{IID}", f"/companies/{CSLUG}",
                      f"/companies/{CSLUG}?tab=locations", "/map", "/about",
                      "/privacy", "/login", "/signup", "/phone", "/check-email?email=averylongemailaddress1234567@paruluniversity.ac.in",
                      "/forgot-password", "/nope"]),
    "student": (os.environ.get("AUDIT_STUDENT"), ["/student/dashboard", "/student/profile", "/student/preferences", "/student/resumes",
                "/student/saved", "/applications", "/interviews", "/notifications", "/settings", f"/internships/{IID}/apply"]),
    "company": (os.environ.get("AUDIT_COMPANY"), ["/company/dashboard", "/company/profile", "/company/verification",
                "/company/internships", "/company/internships/new", "/company/jobs", "/company/jobs/new",
                "/company/applications", "/company/interviews", "/company/reviews", "/company/analytics"]),
    "admin": (os.environ.get("AUDIT_ADMIN"), ["/staff", "/staff/users", "/staff/verifications", "/staff/claims", "/staff/reviews",
              "/staff/companies", "/staff/listings", "/staff/applications", "/staff/reports", "/staff/categories", "/staff/audit-logs"]),
}

JS = """() => {
  const vw = document.documentElement.clientWidth, bad = [];
  const sw = document.documentElement.scrollWidth;
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if ((r.right > vw + 1 || r.left < -1) && !el.classList.contains("skip-link")) {
      // skip if inside a horizontally scrollable ancestor or clipped
      let p = el.parentElement, clipped = false;
      while (p && p !== document.body) {
        const s = getComputedStyle(p);
        if (['auto','scroll','hidden','clip'].includes(s.overflowX)) { clipped = true; break; }
        p = p.parentElement;
      }
      if (clipped) continue;
      const cs = getComputedStyle(el);
      if (cs.position === 'fixed' && cs.visibility === 'hidden') continue;
      bad.push((el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + '.' + [...el.classList].slice(0,3).join('.')) + ' w=' + Math.round(r.width) + ' r=' + Math.round(r.right) + ' "' + (el.innerText||'').slice(0,40).replace(/\\n/g,' ') + '"');
    }
  }
  // small tap targets
  const small = [];
  for (const el of document.querySelectorAll('a,button,input,select,textarea,[role=button]')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if (el.closest('.maplibregl-ctrl, .maplibregl-marker')) continue;
    if ((r.height < 32 || r.width < 32) && !(el.tagName==='A' && getComputedStyle(el).display==='inline')) small.push(el.tagName.toLowerCase()+'.'+[...el.classList].slice(0,2).join('.')+' '+Math.round(r.width)+'x'+Math.round(r.height)+' "'+(el.innerText||el.getAttribute('aria-label')||'').slice(0,25)+'"');
  }
  return {sw, vw, bad: bad.slice(0, 8), small: small.slice(0, 6)};
}"""

report = []
with sync_playwright() as p:
    br = p.chromium.launch(args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"])
    for role, (email, routes) in ROLES.items():
        if role != "public" and not (email and PW):
            continue
        for w in WIDTHS:
            mobile = w < 768
            ctx = br.new_context(viewport={"width": w, "height": 800}, is_mobile=mobile, has_touch=mobile, device_scale_factor=1)
            ctx.route("https://tiles.openfreemap.org/**", lambda r: r.fulfill(status=200, content_type="application/json", body=STYLE))
            pg = ctx.new_page()
            if email:
                pg.goto(B + "/login"); pg.get_by_label("Email").fill(email); pg.get_by_label("Password").fill(PW)
                pg.get_by_role("button", name="Sign in").click(); pg.wait_for_timeout(2500)
            for r in routes:
                pg.goto(B + r)
                try: pg.wait_for_load_state("networkidle", timeout=6000)
                except Exception: pass
                pg.wait_for_timeout(900)
                res = pg.evaluate(JS)
                over = res["sw"] > res["vw"] + 1
                if over or res["bad"]:
                    report.append(f"[{w}] {role} {r}: scrollW={res['sw']} vw={res['vw']}\n    " + "\n    ".join(res["bad"]))
                if str(w) in SHOT:
                    name = (role + r).replace("/", "_").replace("?", "_")[:80]
                    pg.screenshot(path=f"{OUT}{w}-{name}.png", full_page=True)
                    if res["small"] and w == 360:
                        report.append(f"[{w}] small-taps {role} {r}: " + "; ".join(res["small"]))
            ctx.close()
    br.close()
print("\n".join(report) or "NO OVERFLOW")
sys.exit(1 if any("scrollW=" in r for r in report) else 0)
