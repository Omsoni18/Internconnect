import { lazy, Suspense, useEffect, type ComponentType } from "react";
import { createBrowserRouter, Navigate, RouterProvider, useLocation } from "react-router-dom";
import { DashLayout, RequireAuth, SiteLayout } from "./components/layout";
import { Loading } from "./components/ui";
import { ToastProvider } from "./components/toast";
import { AuthProvider, homeFor, useAuth } from "./lib/auth";
import { MetaProvider } from "./lib/meta";
import * as Auth from "./pages/auth/AuthPages";
import CompanyPublic from "./pages/public/CompanyPublic";
import Home from "./pages/public/Home";
import InternshipDetail from "./pages/public/InternshipDetail";
import Search from "./pages/public/Search";
import { About, NotFound, Privacy, Safety, Terms } from "./pages/public/StaticPages";
import { Notifications, Settings } from "./pages/SharedPages";
import StudentDashboard from "./pages/student/Dashboard";
import StudentProfile from "./pages/student/Profile";
import * as S from "./pages/student/StudentPages";

// Code-split the company and admin areas so students and visitors download less JS.
function lazyPage(loader: () => Promise<Record<string, any>>, name: string) {
  const Comp = lazy(() => loader().then((m) => ({ default: m[name] as ComponentType })));
  return (
    <Suspense fallback={<Loading />}>
      <Comp />
    </Suspense>
  );
}
const company = () => import("./pages/company/CompanyPages");
const admin = () => import("./pages/admin/AdminPages");

/** Keeps the unread-notification badge fresh: on navigation and every 60 s. */
function SessionPulse() {
  const { user, reloadUser } = useAuth();
  const loc = useLocation();
  useEffect(() => {
    if (user) reloadUser();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loc.pathname]);
  useEffect(() => {
    if (!user) return;
    const t = window.setInterval(() => document.visibilityState === "visible" && reloadUser(), 60_000);
    return () => window.clearInterval(t);
  }, [user?.id, reloadUser]);
  return null;
}

function DashboardRedirect() {
  const { user, ready } = useAuth();
  if (!ready) return null;
  return <Navigate to={homeFor(user)} replace />;
}

function Root() {
  return (
    <>
      <SessionPulse />
      <SiteLayout />
    </>
  );
}

function RouteError() {
  return (
    <div className="container py-5 text-center" role="alert">
      <div className="mb-3" style={{ fontSize: "2.5rem" }}><i className="bi bi-cone-striped text-warning" /></div>
      <h1 className="h3">Something went wrong on this page</h1>
      <p className="text-muted">Please reload. If it keeps happening, the server may be restarting – try again in a minute.</p>
      <div className="d-flex gap-2 justify-content-center">
        <button className="btn btn-primary" onClick={() => window.location.reload()}>Reload</button>
        <a className="btn btn-outline-primary" href="/">Go home</a>
      </div>
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <Root />,
    errorElement: <RouteError />,
    children: [
      { path: "/", element: <Home /> },
      { path: "/internships", element: <Search /> },
      { path: "/jobs", element: <Search kind="job" /> },
      { path: "/internships/:id/:slug?", element: <InternshipDetail /> },
      { path: "/companies/:slug", element: <CompanyPublic /> },
      { path: "/map", element: lazyPage(() => import("./pages/public/MapPage"), "default") },
      { path: "/lists/:token", element: lazyPage(() => import("./pages/student/SavedPlaces"), "SharedList") },
      { path: "/about", element: <About /> },
      { path: "/privacy", element: <Privacy /> },
      { path: "/terms", element: <Terms /> },
      { path: "/safety", element: <Safety /> },
      { path: "/login", element: <Auth.Login /> },
      { path: "/signup", element: <Auth.Signup /> },
      { path: "/phone", element: <Auth.PhoneLogin /> },
      { path: "/check-email", element: <Auth.CheckEmail /> },
      { path: "/verify-email", element: <Auth.VerifyEmail /> },
      { path: "/forgot-password", element: <Auth.ForgotPassword /> },
      { path: "/reset-password", element: <Auth.ResetPassword /> },
      { path: "/onboarding", element: <Auth.Onboarding /> },
      { path: "/dashboard", element: <DashboardRedirect /> },
      {
        element: <RequireAuth role="student" />,
        children: [
          { path: "/internships/:id/apply", element: <S.Apply /> },
          {
            element: <DashLayout />,
            children: [
              { path: "/student/dashboard", element: <StudentDashboard /> },
              { path: "/student/profile", element: <StudentProfile /> },
              { path: "/student/preferences", element: <S.Preferences /> },
              { path: "/student/resumes", element: <S.Resumes /> },
              { path: "/student/saved", element: <S.Saved /> },
              { path: "/applications", element: <S.MyApplications /> },
              { path: "/applications/:id", element: <S.ApplicationDetail /> },
              { path: "/interviews", element: <S.StudentInterviews /> },
            ],
          },
        ],
      },
      {
        element: <RequireAuth role="company" />,
        children: [
          {
            element: <DashLayout />,
            children: [
              { path: "/company/dashboard", element: lazyPage(company, "CompanyDashboard") },
              { path: "/company/profile", element: lazyPage(company, "CompanyProfile") },
              { path: "/company/verification", element: lazyPage(company, "Verification") },
              { path: "/company/internships", element: lazyPage(company, "Listings") },
              { path: "/company/internships/new", element: lazyPage(company, "ListingForm") },
              { path: "/company/internships/:id/edit", element: lazyPage(company, "ListingForm") },
              { path: "/company/jobs", element: lazyPage(company, "JobListings") },
              { path: "/company/jobs/new", element: lazyPage(company, "JobForm") },
              { path: "/company/jobs/:id/edit", element: lazyPage(company, "JobForm") },
              { path: "/company/applications", element: lazyPage(company, "Applicants") },
              { path: "/company/applications/:id", element: lazyPage(company, "ApplicantDetail") },
              { path: "/company/interviews", element: lazyPage(company, "CompanyInterviews") },
              { path: "/company/reviews", element: lazyPage(company, "CompanyReviewsPage") },
              { path: "/company/analytics", element: lazyPage(company, "CompanyAnalytics") },
              { path: "/company/interviews/:id/edit", element: lazyPage(company, "InterviewEdit") },
            ],
          },
        ],
      },
      {
        element: <RequireAuth role="admin" />,
        children: [
          {
            element: <DashLayout />,
            children: [
              { path: "/staff", element: lazyPage(admin, "AdminOverview") },
              { path: "/staff/users", element: lazyPage(admin, "AdminUsers") },
              { path: "/staff/verifications", element: lazyPage(admin, "AdminVerifications") },
              { path: "/staff/verifications/:id", element: lazyPage(admin, "AdminVerificationDetail") },
              { path: "/staff/claims", element: lazyPage(admin, "AdminClaims") },
              { path: "/staff/map-suggestions", element: lazyPage(admin, "AdminContributions") },
              { path: "/staff/reviews", element: lazyPage(admin, "AdminReviews") },
              { path: "/staff/companies", element: lazyPage(admin, "AdminCompanies") },
              { path: "/staff/listings", element: lazyPage(admin, "AdminListings") },
              { path: "/staff/applications", element: lazyPage(admin, "AdminApplications") },
              { path: "/staff/reports", element: lazyPage(admin, "AdminReports") },
              { path: "/staff/categories", element: lazyPage(admin, "AdminCategories") },
              { path: "/staff/audit-logs", element: lazyPage(admin, "AdminAuditLogs") },
            ],
          },
        ],
      },
      {
        element: <RequireAuth />,
        children: [{ element: <DashLayout />, children: [
          { path: "/notifications", element: <Notifications /> },
          { path: "/settings", element: <Settings /> },
        ] }],
      },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

export default function App() {
  return (
    <ToastProvider>
      <MetaProvider>
        <AuthProvider>
          <RouterProvider router={router} />
        </AuthProvider>
      </MetaProvider>
    </ToastProvider>
  );
}
