import { lazy, Suspense } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { useToast } from "../../components/toast";
import { directionsUrl } from "../../lib/maps";
import InternshipCard, { internshipPath, SaveButton } from "../../components/InternshipCard";
import ReportBox from "../../components/ReportBox";
import { ErrorState, Loading, LogoBox, StatusBadge } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { daysLeftLabel, fmtDate } from "../../lib/format";
import { useApi, useDocumentTitle } from "../../lib/hooks";
import { label, useMeta } from "../../lib/meta";
import type { InternshipDetail as T } from "../../lib/types";

const CompanyPinMap = lazy(() => import("../../components/MapView").then((m) => ({ default: m.CompanyPinMap })));
const lines = (s: string) => s.split("\n").map((l) => l.replace(/^[-•\s]+/, "").trim()).filter(Boolean);

export default function InternshipDetail() {
  const { id, slug } = useParams();
  const { user } = useAuth();
  const { meta } = useMeta();
  const { data: i, error, loading, reload } = useApi<T>(`/internships/${id}/`);
  const toast = useToast();
  useDocumentTitle(i ? `${i.title} at ${i.company.name}` : "Internship");

  if (loading && !i) return <Loading />;
  if (error || !i) return <div className="container py-5"><ErrorState error={error} retry={reload} /></div>;
  if (slug !== i.slug) return <Navigate to={internshipPath(i)} replace />;
  const ch = meta?.choices || {};
  const isJob = i.kind === "job";
  const listBase = isJob ? "/jobs" : "/internships";
  const share = async () => {
    const url = window.location.href;
    try {
      if (navigator.share) await navigator.share({ title: `${i.title} at ${i.company.name}`, url });
      else { await navigator.clipboard.writeText(url); toast("Link copied"); }
    } catch { /* dismissed */ }
  };
  const offices = i.offices || [];

  return (
    <>
      <header className="page-header">
        <div className="container">
          <nav aria-label="breadcrumb">
            <ol className="breadcrumb small mb-3">
              <li className="breadcrumb-item"><Link className="link-light" to={listBase}>{isJob ? "Jobs" : "Internships"}</Link></li>
              <li className="breadcrumb-item"><Link className="link-light" to={`${listBase}?category=${i.category.slug}`}>{i.category.name}</Link></li>
            </ol>
          </nav>
          <div className="d-flex gap-3 align-items-center">
            <LogoBox src={i.company.logo} name={i.company.name} size="lg" />
            <div>
              {isJob && <span className="chip chip-orange mb-1">Job vacancy</span>}
              {i.department && <span className="chip mb-1 ms-1">{i.department}</span>}
              <h1 className="h2 mb-1">{i.title}</h1>
              <Link className="link-light fw-semibold" to={`/companies/${i.company.slug}`}>{i.company.name}</Link>
              {i.company.is_verified && <> <i className="bi bi-patch-check-fill text-warning" title="Verified company" /></>}
            </div>
          </div>
        </div>
      </header>
      <div className="container pull-up pb-5">
        {!i.is_live && (
          <div className="alert alert-warning"><i className="bi bi-eye-slash me-1" />This listing is not public ({i.status}{i.moderation !== "approved" ? `, ${i.moderation}` : ""}{i.days_left < 0 ? ", deadline passed" : ""}).</div>
        )}
        <div className="row g-4">
          <div className="col-lg-8">
            <div className="card mb-4"><div className="card-body">
              <div className="row g-3 text-center text-sm-start">
                <div className="col-6 col-sm-3"><div className="small text-muted">{isJob ? "Salary (CTC)" : "Stipend"}</div><div className="stipend">{i.stipend}</div></div>
                {isJob
                  ? <div className="col-6 col-sm-3"><div className="small text-muted">Employment</div><div className="fw-semibold">{i.type_label}</div></div>
                  : <div className="col-6 col-sm-3"><div className="small text-muted">Duration</div><div className="fw-semibold">{i.duration_months} month{(i.duration_months || 0) > 1 ? "s" : ""}</div></div>}
                <div className="col-6 col-sm-3"><div className="small text-muted">Location</div><div className="fw-semibold">{i.location}</div></div>
                <div className="col-6 col-sm-3"><div className="small text-muted">Apply by</div><div className="fw-semibold">{fmtDate(i.deadline)}</div></div>
              </div>
              <div className="d-flex flex-wrap gap-2 mt-3">
                <span className="chip chip-blue"><i className="bi bi-laptop" />{label(ch.work_mode, i.work_mode)}</span>
                <span className="chip"><i className="bi bi-clock" />{label(ch.internship_type, i.internship_type)}</span>
                <span className="chip"><i className="bi bi-mortarboard" />{label(ch.qualification, i.qualification)}</span>
                <span className="chip"><i className="bi bi-person-workspace" />{label(ch.experience, i.experience)}</span>
                <span className="chip"><i className="bi bi-people" />{i.openings} opening{i.openings > 1 ? "s" : ""}</span>
                {i.start_date && <span className="chip"><i className="bi bi-calendar" />Starts {fmtDate(i.start_date, { day: "2-digit", month: "short" })}</span>}
                {i.working_hours && <span className="chip"><i className="bi bi-alarm" />{i.working_hours}</span>}
                {i.experience === "fresher" && <span className="chip chip-green"><i className="bi bi-stars" />Fresher-friendly</span>}
              </div>
            </div></div>
            <div className="card mb-4"><div className="card-body prose">
              <h2 className="section-title">About the {isJob ? "job" : "internship"}</h2>
              {i.description.split(/\n{2,}/).map((p, k) => <p key={k} className="text-pre-line">{p}</p>)}
              {i.responsibilities && <><h2 className="section-title mt-4">Responsibilities</h2><ul>{lines(i.responsibilities).map((l, k) => <li key={k}>{l}</li>)}</ul></>}
              {i.requirements && <><h2 className="section-title mt-4">Who can apply</h2><ul>{lines(i.requirements).map((l, k) => <li key={k}>{l}</li>)}</ul></>}
              {i.skills.length > 0 && <><h2 className="section-title mt-4">Skills required</h2><div className="d-flex flex-wrap gap-2">{i.skills.map((s) => <Link key={s} className="chip chip-blue text-decoration-none" to={`/${isJob ? "jobs" : "internships"}?skills=${encodeURIComponent(s)}`}>{s}</Link>)}</div></>}
              {i.learning_outcomes && <><h2 className="section-title mt-4">{isJob ? "What you'll learn" : "Learning outcomes"}</h2><ul>{lines(i.learning_outcomes).map((l, k) => <li key={k}>{l}</li>)}</ul></>}
              {i.perks_list.length > 0 && <><h2 className="section-title mt-4">Perks</h2><div className="d-flex flex-wrap gap-2">{i.perks_list.map((p) => <span key={p} className="chip chip-green"><i className="bi bi-check2" />{p}</span>)}</div></>}
              {i.address && !offices.length && <><h2 className="section-title mt-4">Address</h2><p>{i.address}</p></>}
              <h2 className="section-title mt-4">How to apply</h2>
              <ol className="small">
                <li>Apply with your InternConnect profile and resume{i.questions?.length ? ` and answer ${i.questions.length} short question${i.questions.length > 1 ? "s" : ""} from the company` : ""}{offices.length > 1 ? ", choosing the office you prefer" : ""}.</li>
                <li>{i.company.name} reviews applications and shortlists candidates.</li>
                <li>Shortlisted candidates are invited to an interview – you'll be notified here and by email.</li>
                <li>Selected candidates receive the offer. Apply by {fmtDate(i.deadline)}.</li>
              </ol>
            </div></div>
            {offices.length > 0 && (
              <div className="card mb-4"><div className="card-body">
                <h2 className="section-title">{offices.length > 1 ? `Offices (${offices.length})` : "Location"}</h2>
                <Suspense fallback={<div style={{ height: 200 }} />}>
                  <CompanyPinMap company={{ name: i.company.name, logo: i.company.logo, location: offices[0].location }} height={200} />
                </Suspense>
                <ul className="list-unstyled mt-3 mb-0 d-grid gap-2">
                  {offices.map((o) => (
                    <li key={o.id} className="d-flex gap-2 align-items-start">
                      <i className="bi bi-geo-alt text-muted mt-1" />
                      <span className="flex-grow-1 small"><b>{o.name}</b><span className="d-block text-muted">{o.address}, {o.city_name}</span></span>
                      <a className="btn btn-ghost btn-sm" href={directionsUrl({ name: `${i.company.name} ${o.name}`, location: o.location })} target="_blank" rel="noopener noreferrer"><i className="bi bi-sign-turn-right me-1" />Directions</a>
                    </li>
                  ))}
                </ul>
              </div></div>
            )}
            <div className="card"><div className="card-body">
              <h2 className="section-title">About {i.company.name}</h2>
              {(i.company as any).industry && <div className="small mb-2"><span className="chip">{(i.company as any).industry}</span>{(i.company as any).company_size && <span className="chip ms-1">{(i.company as any).company_size}</span>}</div>}
              {(i.company as any).specialization && <p className="small mb-2"><b>Specialises in:</b> {(i.company as any).specialization}</p>}
              <p className="text-muted">{(i.company.description || i.company.tagline || "").slice(0, 500)}</p>
              <Link className="fw-semibold" to={`/companies/${i.company.slug}`}>View company profile <i className="bi bi-arrow-right" /></Link>
            </div></div>
          </div>
          <div className="col-lg-4">
            <div className="sticky-apply">
              <div className="card mb-3"><div className="card-body">
                {i.is_owner ? (
                  <>
                    <Link className="btn btn-primary w-100 mb-2" to={`/company/internships/${i.id}/edit`}><i className="bi bi-pencil me-1" />Edit listing</Link>
                    <Link className="btn btn-outline-primary w-100" to={`/company/applications?internship=${i.id}`}>View applicants</Link>
                  </>
                ) : i.application ? (
                  <>
                    <div className="text-center mb-3"><StatusBadge status={i.application.status} label={i.application.status_label} className="fs-6" /></div>
                    <Link className="btn btn-primary w-100" to={`/applications/${i.application.id}`}>Track application</Link>
                  </>
                ) : user && user.role !== "student" ? (
                  <p className="small text-muted mb-0">Sign in with a student account to apply.</p>
                ) : i.is_live ? (
                  <>
                    <Link className="btn btn-accent btn-lg w-100 mb-2" to={user ? `/internships/${i.id}/apply` : `/login?next=${encodeURIComponent(`/internships/${i.id}/apply`)}`}>Apply now</Link>
                    {user?.role === "student" && <SaveButton id={i.id} initial={!!i.saved} className="btn btn-outline-primary w-100" withText />}
                  </>
                ) : null}
                <button type="button" className="btn btn-ghost w-100 mt-1" onClick={share}><i className="bi bi-share me-1" />Share</button>
                <Link className="btn btn-ghost w-100" to={`/companies/${i.company.slug}`}><i className="bi bi-building me-1" />View company</Link>
                <hr />
                <div className="small text-muted d-grid gap-1">
                  <span><i className="bi bi-hourglass-split me-1" />{daysLeftLabel(i.days_left)}</span>
                  <span><i className="bi bi-eye me-1" />{i.views_count.toLocaleString("en-IN")} views</span>
                  <span><i className="bi bi-calendar-check me-1" />Posted {fmtDate(i.published_at || i.created_at)}</span>
                </div>
              </div></div>
              {i.recruiter && (
                <div className="card mb-3"><div className="card-body small">
                  <div className="fw-semibold mb-1"><i className="bi bi-person-badge me-1" />Recruiter</div>
                  {i.recruiter.name && <div>{i.recruiter.name}</div>}
                  {i.recruiter.email && <a href={`mailto:${i.recruiter.email}`}>{i.recruiter.email}</a>}
                </div></div>
              )}
              <div className="card"><div className="card-body">
                <div className="small"><i className="bi bi-shield-check text-success me-1" /><strong>Never pay to apply.</strong> Report this listing if anyone asks you for money.</div>
                {user && !i.is_owner && <div className="mt-2"><ReportBox endpoint={`/internships/${i.id}/report/`} what="listing" /></div>}
              </div></div>
            </div>
          </div>
        </div>
        {!!i.similar?.length && (
          <>
            <h2 className="h4 mt-5 mb-3">Similar {isJob ? "jobs" : "internships"}</h2>
            <div className="row g-3">{i.similar.map((s) => <div className="col-md-6 col-lg-3" key={s.id}><InternshipCard i={s} /></div>)}</div>
          </>
        )}
      </div>
    </>
  );
}
