import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { homeFor, useAuth } from "../lib/auth";
import { useMeta } from "../lib/meta";
import type { Role } from "../lib/types";
import { Avatar, Loading } from "./ui";

function Brand({ light = false }: { light?: boolean }) {
  return (
    <Link className={`brand ${light ? "text-white" : ""}`} to="/">
      <img src="/logo-mark.svg" className="brand-mark" alt="" width={34} height={34} />
      <span className={light ? "text-white" : ""}>
        Intern<span className="dot">Connect</span>
      </span>
    </Link>
  );
}

export function Navbar() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [menu, setMenu] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const loc = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    setOpen(false);
    setMenu(false);
  }, [loc.pathname]);
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenu(false);
    };
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, []);

  const nl = ({ isActive }: { isActive: boolean }) => `nav-link ${isActive ? "active" : ""}`;
  const photo = user?.profile?.type === "student" ? user.profile.photo : user?.profile?.type === "company" ? user.profile.logo : null;

  return (
    <nav className="navbar navbar-expand-xl ic-nav sticky-top" aria-label="Main navigation">
      <div className="container">
        <Brand />
        <button className="navbar-toggler border-0" type="button" aria-controls="mainNav" aria-expanded={open} aria-label="Toggle navigation" onClick={() => setOpen(!open)}>
          <span className="navbar-toggler-icon" />
        </button>
        <div className={`collapse navbar-collapse ${open ? "show" : ""}`} id="mainNav">
          <ul className="navbar-nav me-auto ms-xl-4 gap-xl-1">
            <li className="nav-item"><NavLink className={nl} to="/internships">Internships</NavLink></li>
            <li className="nav-item"><NavLink className={nl} to="/jobs">Jobs</NavLink></li>
            <li className="nav-item"><NavLink className={nl} to="/map"><i className="bi bi-map me-1" />Explore map</NavLink></li>
            {user?.role === "student" && (
              <>
                <li className="nav-item"><NavLink className={nl} to="/applications">My applications</NavLink></li>
                <li className="nav-item"><NavLink className={nl} to="/interviews">Interviews</NavLink></li>
              </>
            )}
            {user?.role === "company" && (
              <>
                <li className="nav-item"><NavLink className={nl} to="/company/internships">Listings</NavLink></li>
                <li className="nav-item"><NavLink className={nl} to="/company/applications">Applicants</NavLink></li>
              </>
            )}
            {!user && <li className="nav-item"><Link className="nav-link" to="/signup?role=company">For employers</Link></li>}
            {user?.is_admin && (
              <li className="nav-item"><NavLink className={nl} to="/staff"><i className="bi bi-shield-lock" /> Admin</NavLink></li>
            )}
          </ul>
          <div className="d-flex align-items-center gap-2 mt-3 mt-xl-0">
            {user ? (
              <>
                <Link className="btn btn-ghost btn-icon position-relative" to="/notifications" aria-label={`Notifications${user.unread_notifications ? `, ${user.unread_notifications} unread` : ""}`}>
                  <i className="bi bi-bell fs-5" />
                  {user.unread_notifications > 0 && <span className="notif-dot">{user.unread_notifications}</span>}
                </Link>
                {user.role === "company" && (
                  <>
                    <Link className="btn btn-accent d-none d-sm-inline-flex" to="/company/internships/new"><i className="bi bi-plus-lg me-1" />Post internship</Link>
                    <Link className="btn btn-outline-primary d-none d-xxl-inline-flex" to="/company/jobs/new"><i className="bi bi-briefcase me-1" />Post a job</Link>
                  </>
                )}
                <div className="dropdown" ref={menuRef}>
                  <button className="btn btn-ghost d-flex align-items-center gap-2 px-2" aria-expanded={menu} aria-haspopup="menu" aria-label="Account menu" onClick={(e) => { e.stopPropagation(); setMenu(!menu); }}>
                    <Avatar src={photo} name={user.full_name || user.email || user.phone || "?"} />
                    <span className="d-none d-xl-inline fw-semibold text-truncate mw-140">{(user.full_name || user.email || user.phone || "").split(" ")[0]}</span>
                    <i className="bi bi-chevron-down small" />
                  </button>
                  <ul className={`dropdown-menu dropdown-menu-end shadow border-0 p-2 ${menu ? "show" : ""}`} role="menu">
                    <li className="px-3 py-2 small text-muted">{user.email || user.phone}</li>
                    <li><Link className="dropdown-item rounded" to={homeFor(user)}><i className="bi bi-grid me-2" />Dashboard</Link></li>
                    {user.role === "student" && (
                      <>
                        <li><Link className="dropdown-item rounded" to="/student/profile"><i className="bi bi-person me-2" />My profile</Link></li>
                        <li><Link className="dropdown-item rounded" to="/student/resumes"><i className="bi bi-file-earmark-person me-2" />Resumes</Link></li>
                        <li><Link className="dropdown-item rounded" to="/student/saved"><i className="bi bi-bookmark me-2" />Saved</Link></li>
                      </>
                    )}
                    {user.role === "company" && (
                      <>
                        <li><Link className="dropdown-item rounded" to="/company/profile"><i className="bi bi-building me-2" />Company profile</Link></li>
                        <li><Link className="dropdown-item rounded" to="/company/interviews"><i className="bi bi-calendar-event me-2" />Interviews</Link></li>
                      </>
                    )}
                    <li><Link className="dropdown-item rounded" to="/settings"><i className="bi bi-gear me-2" />Settings</Link></li>
                    <li><hr className="dropdown-divider" /></li>
                    <li>
                      <button className="dropdown-item rounded text-danger" onClick={async () => { await logout(); navigate("/"); }}>
                        <i className="bi bi-box-arrow-right me-2" />Sign out
                      </button>
                    </li>
                  </ul>
                </div>
              </>
            ) : (
              <>
                <Link className="btn btn-ghost" to="/login">Sign in</Link>
                <Link className="btn btn-accent" to="/signup">Get started</Link>
              </>
            )}
          </div>
        </div>
      </div>
    </nav>
  );
}

export function Footer() {
  return (
    <footer className="site mt-5 pt-5 pb-4">
      <div className="container">
        <div className="row g-4">
          <div className="col-lg-4">
            <Brand light />
            <p className="small mt-3 mb-0">Verified internships for students and freshers in every field, from engineering and commerce to law, pharmacy and design. Built for India.</p>
          </div>
          <div className="col-6 col-lg-2">
            <h6>Students</h6>
            <ul className="list-unstyled small d-grid gap-2">
              <li><Link to="/internships">Browse internships</Link></li>
              <li><Link to="/internships?work_mode=remote">Remote internships</Link></li>
              <li><Link to="/signup">Create profile</Link></li>
            </ul>
          </div>
          <div className="col-6 col-lg-2">
            <h6>Employers</h6>
            <ul className="list-unstyled small d-grid gap-2">
              <li><Link to="/signup?role=company">Post an internship</Link></li>
              <li><Link to="/safety">Verification process</Link></li>
            </ul>
          </div>
          <div className="col-6 col-lg-2">
            <h6>Company</h6>
            <ul className="list-unstyled small d-grid gap-2">
              <li><Link to="/about">About</Link></li>
              <li><Link to="/safety">Trust &amp; safety</Link></li>
            </ul>
          </div>
          <div className="col-6 col-lg-2">
            <h6>Legal</h6>
            <ul className="list-unstyled small d-grid gap-2">
              <li><Link to="/privacy">Privacy policy</Link></li>
              <li><Link to="/terms">Terms of use</Link></li>
            </ul>
          </div>
        </div>
        <hr className="border-secondary-subtle my-4" />
        <div className="d-flex flex-wrap justify-content-between small gap-2">
          <span>© {new Date().getFullYear()} InternConnect. All rights reserved.</span>
          <span>InternConnect never charges students to apply. <Link to="/safety">Report a fee request</Link>.</span>
        </div>
        <div className="small mt-2 opacity-75">
          Maps and offices © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a> ·
          Place names © <a href="https://www.geonames.org" target="_blank" rel="noopener noreferrer">GeoNames</a> (CC BY 4.0)
        </div>
      </div>
    </footer>
  );
}

export function SiteLayout() {
  const { error } = useMeta();
  const loc = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0); // braces matter: newer browsers return a Promise from scrollTo
  }, [loc.pathname]);
  return (
    <div className="d-flex flex-column min-vh-100">
      <a className="skip-link" href="#main">Skip to content</a>
      <Navbar />
      {error && <div className="alert alert-warning rounded-0 mb-0 text-center">{error}</div>}
      <main id="main" className="flex-grow-1">
        <Outlet />
      </main>
      {!loc.pathname.match(/^\/(login|signup|phone|onboarding|map)/) && <Footer />}
    </div>
  );
}

/** Route guard: requires sign-in (and optionally a role). Redirects unfinished onboarding. */
export function RequireAuth({ role, children }: { role?: Role | "admin"; children?: ReactNode }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <Loading />;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (!user.role && !user.is_admin && loc.pathname !== "/onboarding") return <Navigate to="/onboarding" replace />;
  if (role === "admin" && !user.is_admin) return <Forbidden />;
  if (role && role !== "admin" && user.role !== role) return <Forbidden />;
  return <>{children ?? <Outlet />}</>;
}

function Forbidden() {
  return (
    <div className="container py-5">
      <div className="empty">
        <div className="ico"><i className="bi bi-lock" /></div>
        <h1 className="h4">Access denied</h1>
        <p>This page isn't available for your account type.</p>
        <Link className="btn btn-primary" to="/">Go home</Link>
      </div>
    </div>
  );
}

const SIDEBARS: Record<string, { label?: string; to?: string; icon?: string; text?: string; end?: boolean }[]> = {
  student: [
    { label: "Student" },
    { to: "/student/dashboard", icon: "grid", text: "Dashboard" },
    { to: "/internships", icon: "search", text: "Find internships" },
    { to: "/jobs", icon: "briefcase", text: "Find jobs" },
    { to: "/map", icon: "map", text: "Companies map" },
    { to: "/applications", icon: "send", text: "Applications" },
    { to: "/interviews", icon: "calendar-event", text: "Interviews" },
    { to: "/student/saved", icon: "bookmark", text: "Saved" },
    { label: "Profile" },
    { to: "/student/profile", icon: "person", text: "My profile", end: true },
    { to: "/student/preferences", icon: "sliders", text: "Preferences" },
    { to: "/student/resumes", icon: "file-earmark-person", text: "Resumes" },
    { to: "/notifications", icon: "bell", text: "Notifications" },
    { to: "/settings", icon: "gear", text: "Settings" },
  ],
  company: [
    { label: "Employer" },
    { to: "/company/dashboard", icon: "grid", text: "Dashboard" },
    { to: "/company/internships", icon: "mortarboard", text: "Internships" },
    { to: "/company/jobs", icon: "briefcase", text: "Jobs" },
    { to: "/company/applications", icon: "people", text: "Applicants" },
    { to: "/company/interviews", icon: "calendar-event", text: "Interviews" },
    { to: "/company/reviews", icon: "star", text: "Reviews" },
    { to: "/company/analytics", icon: "bar-chart-line", text: "Analytics" },
    { label: "Company" },
    { to: "/company/profile", icon: "building", text: "Company profile" },
    { to: "/company/verification", icon: "patch-check", text: "Verification" },
    { to: "/notifications", icon: "bell", text: "Notifications" },
    { to: "/settings", icon: "gear", text: "Settings" },
  ],
  admin: [
    { label: "Admin" },
    { to: "/staff", icon: "speedometer2", text: "Overview", end: true },
    { to: "/staff/users", icon: "people", text: "Users" },
    { to: "/staff/verifications", icon: "patch-check", text: "Verifications" },
    { to: "/staff/claims", icon: "geo-alt", text: "Map claims" },
    { to: "/staff/map-suggestions", icon: "pin-map", text: "Map suggestions" },
    { to: "/staff/reviews", icon: "star", text: "Reviews" },
    { to: "/staff/companies", icon: "building", text: "Companies" },
    { to: "/staff/listings", icon: "flag", text: "Listings" },
    { to: "/staff/applications", icon: "send", text: "Applications" },
    { to: "/staff/reports", icon: "exclamation-octagon", text: "Complaints" },
    { to: "/staff/categories", icon: "tags", text: "Categories" },
    { to: "/staff/audit-logs", icon: "journal-text", text: "Audit logs" },
    { label: "Account" },
    { to: "/notifications", icon: "bell", text: "Notifications" },
    { to: "/settings", icon: "gear", text: "Settings" },
  ],
};

export function DashLayout({ children }: { children?: ReactNode }) {
  const { user } = useAuth();
  const items = SIDEBARS[user?.is_admin ? "admin" : user?.role || "student"] || [];
  const navRef = useRef<HTMLUListElement>(null);
  const { pathname } = useLocation();
  // On phones the sidebar is a swipeable tab bar: keep the current tab in view.
  useEffect(() => {
    const ul = navRef.current, a = ul?.querySelector<HTMLElement>("a.active");
    if (ul && a && ul.scrollWidth > ul.clientWidth) ul.scrollLeft = a.offsetLeft - ul.clientWidth / 2 + a.offsetWidth / 2;
  }, [pathname]);
  return (
    <div className="container py-3 py-md-4 py-lg-5">
      <div className="dash">
        <aside className="side" aria-label="Section navigation">
          <div className="card">
            <nav>
              <ul className="side-nav" ref={navRef}>
                {items.map((it, i) =>
                  it.label ? (
                    <li key={i} className="label">{it.label}</li>
                  ) : (
                    <li key={i}>
                      <NavLink to={it.to!} end={it.end} className={({ isActive }) => (isActive ? "active" : "")}>
                        <i className={`bi bi-${it.icon}`} />
                        {it.text}
                        {it.to === "/notifications" && !!user?.unread_notifications && <span className="count">{user.unread_notifications}</span>}
                        {it.to === "/company/verification" && user?.profile?.type === "company" && !user.profile.is_verified && <span className="count">!</span>}
                      </NavLink>
                    </li>
                  ),
                )}
              </ul>
            </nav>
          </div>
        </aside>
        <div className="min-w-0">{children ?? <Outlet />}</div>
      </div>
    </div>
  );
}
