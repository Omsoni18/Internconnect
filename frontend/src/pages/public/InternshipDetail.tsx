import { Link, Navigate, useParams } from "react-router-dom";
import InternshipCard, { internshipPath, SaveButton } from "../../components/InternshipCard";
import ReportBox from "../../components/ReportBox";
import { ErrorState, Loading, LogoBox, StatusBadge } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { daysLeftLabel, fmtDate } from "../../lib/format";
import { useApi, useDocumentTitle } from "../../lib/hooks";
import { label, useMeta } from "../../lib/meta";
import type { InternshipDetail as T } from "../../lib/types";

const lines = (s: string) => s.split("\n").map((l) => l.replace(/^[-•\s]+/, "").trim()).filter(Boolean);

export default function InternshipDetail() {
  const { id, slug } = useParams();
  const { user } = useAuth();
  const { meta } = useMeta();
  const { data: i, error, loading, reload } = useApi<T>(`/internships/${id}/`);
  useDocumentTitle(i ? `${i.title} at ${i.company.name}` : "Internship");

  if (loading && !i) return <Loading />;
  if (error || !i) return <div className="container py-5"><ErrorState error={error} retry={reload} /></div>;
  if (slug !== i.slug) return <Navigate to={internshipPath(i)} replace />;
  const ch = meta?.choices || {};
  const isJob = i.kind === "job";
  const listBase = isJob ? "/jobs" : "/internships";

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
              </div>
            </div></div>
            <div className="card mb-4"><div className="card-body prose">
              <h2 className="section-title">About the {isJob ? "job" : "internship"}</h2>
              {i.description.split(/\n{2,}/).map((p, k) => <p key={k} className="text-pre-line">{p}</p>)}
              {i.responsibilities && <><h2 className="section-title mt-4">Responsibilities</h2><ul>{lines(i.responsibilities).map((l, k) => <li key={k}>{l}</li>)}</ul></>}
              {i.requirements && <><h2 className="section-title mt-4">Who can apply</h2><ul>{lines(i.requirements).map((l, k) => <li key={k}>{l}</li>)}</ul></>}
              {i.skills.length > 0 && <><h2 className="section-title mt-4">Skills required</h2><div className="d-flex flex-wrap gap-2">{i.skills.map((s) => <Link key={s} className="chip chip-blue text-decoration-none" to={`/${isJob ? "jobs" : "internships"}?skills=${encodeURIComponent(s)}`}>{s}</Link>)}</div></>}
              {i.perks_list.length > 0 && <><h2 className="section-title mt-4">Perks</h2><div className="d-flex flex-wrap gap-2">{i.perks_list.map((p) => <span key={p} className="chip chip-green"><i className="bi bi-check2" />{p}</span>)}</div></>}
              {i.address && <><h2 className="section-title mt-4">Address</h2><p>{i.address}</p></>}
            </div></div>
            <div className="card"><div className="card-body">
              <h2 className="section-title">About {i.company.name}</h2>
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
                <hr />
                <div className="small text-muted d-grid gap-1">
                  <span><i className="bi bi-hourglass-split me-1" />{daysLeftLabel(i.days_left)}</span>
                  <span><i className="bi bi-eye me-1" />{i.views_count.toLocaleString("en-IN")} views</span>
                  <span><i className="bi bi-calendar-check me-1" />Posted {fmtDate(i.published_at || i.created_at)}</span>
                </div>
              </div></div>
              <div className="card"><div className="card-body">
                <div className="small"><i className="bi bi-shield-check text-success me-1" /><strong>Never pay to apply.</strong> Report this listing if anyone asks you for money.</div>
                {user && !i.is_owner && <div className="mt-2"><ReportBox endpoint={`/internships/${i.id}/report/`} what="listing" /></div>}
              </div></div>
            </div>
          </div>
        </div>
        {!!i.similar?.length && (
          <>
            <h2 className="h4 mt-5 mb-3">Similar internships</h2>
            <div className="row g-3">{i.similar.map((s) => <div className="col-md-6 col-lg-3" key={s.id}><InternshipCard i={s} /></div>)}</div>
          </>
        )}
      </div>
    </>
  );
}
