import { lazy, Suspense, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { SelectField, TextArea, TextField } from "../../components/fields";
import InternshipCard from "../../components/InternshipCard";
import ReportBox from "../../components/ReportBox";
import { useToast } from "../../components/toast";
import { Empty, ErrorState, Loading, LogoBox, Stars } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fmtDate } from "../../lib/format";
import { useApi, useDocumentTitle } from "../../lib/hooks";
import { directionsUrl } from "../../lib/maps";

const CompanyPinMap = lazy(() => import("../../components/MapView").then((m) => ({ default: m.CompanyPinMap })));

export default function CompanyPublic() {
  const { slug } = useParams();
  const { user } = useAuth();
  const toast = useToast();
  const { data: c, error, loading, reload } = useApi<any>(`/companies/${slug}/`);
  const [rv, setRv] = useState({ rating: "5", title: "", body: "" });
  const [tabState, setTab] = useState<"internship" | "job" | null>(null);
  useDocumentTitle(c?.name || "Company");
  if (loading && !c) return <Loading />;
  if (error || !c) return <div className="container py-5"><ErrorState error={error} /></div>;
  const interns = c.listings.filter((i: any) => i.kind !== "job");
  const jobs = c.listings.filter((i: any) => i.kind === "job");
  const tab = tabState || (interns.length || !jobs.length ? "internship" : "job");
  const shown = tab === "job" ? jobs : interns;

  return (
    <>
      <header className="page-header">
        <div className="container d-flex gap-3 align-items-center">
          <LogoBox src={c.logo} name={c.name} size="lg" />
          <div>
            <h1 className="h2 mb-1">{c.name} {c.is_verified && <i className="bi bi-patch-check-fill text-warning" title="Verified company" />}</h1>
            <p className="mb-1">{c.tagline}</p>
            {c.average_rating != null && c.review_count > 0 && (
              <div className="small d-flex align-items-center gap-1"><Stars value={c.average_rating} /> <b>{c.average_rating.toFixed(1)}</b> <span className="opacity-75">({c.review_count} review{c.review_count > 1 ? "s" : ""})</span></div>
            )}
          </div>
        </div>
      </header>
      <div className="container pull-up pb-5">
        <div className="row g-4">
          <div className="col-lg-8">
            <div className="card mb-4"><div className="card-body prose">
              <h2 className="section-title">About</h2>
              <p className="text-pre-line">{c.description || "This company hasn't added a description yet."}</p>
            </div></div>
            <div className="kind-switch mb-3" role="tablist">
              <button type="button" role="tab" aria-selected={tab === "internship"} className={tab === "internship" ? "active" : ""} onClick={() => setTab("internship")}><i className="bi bi-mortarboard me-1" />Internships ({interns.length})</button>
              <button type="button" role="tab" aria-selected={tab === "job"} className={tab === "job" ? "active" : ""} onClick={() => setTab("job")}><i className="bi bi-briefcase me-1" />Jobs ({jobs.length})</button>
            </div>
            {shown.length ? (
              <div className="row g-3 mb-4">{shown.map((i: any) => <div className="col-md-6" key={i.id}><InternshipCard i={i} /></div>)}</div>
            ) : (
              <div className="card mb-4"><Empty icon="briefcase" title={tab === "job" ? "No open jobs right now" : "No open internships right now"} /></div>
            )}
            <div className="card">
              <div className="card-header d-flex justify-content-between">Student reviews {c.average_rating != null && <span><Stars value={c.average_rating} /> <span className="small text-muted">{c.average_rating.toFixed(1)}</span></span>}</div>
              {c.reviews.map((r: any) => (
                <div className="list-row align-items-start" key={r.id}><div>
                  <Stars value={r.rating} />
                  <div className="fw-semibold">{r.title}</div>
                  <div className="small text-pre-line">{r.body}</div>
                  <div className="small text-muted mt-1">{r.author} · {fmtDate(r.created_at, { month: "short", year: "numeric" })}</div>
                </div></div>
              ))}
              {!c.reviews.length && <div className="card-body small text-muted">No reviews yet.</div>}
              {c.can_review && (
                <div className="card-body border-top">
                  <h3 className="h6">Share your experience</h3>
                  <form onSubmit={async (e) => {
                    e.preventDefault();
                    try {
                      await api(`/companies/${slug}/reviews/`, { body: { ...rv, rating: Number(rv.rating) } });
                      toast("Thanks for your review!");
                      reload();
                    } catch (err: any) { toast(err.message, "danger"); }
                  }}>
                    <div className="row gx-3">
                      <div className="col-md-4"><SelectField label="Rating" value={rv.rating} onChange={(v) => setRv({ ...rv, rating: v })} options={[5, 4, 3, 2, 1].map((n) => ({ value: String(n), label: `${n} star${n > 1 ? "s" : ""}` }))} /></div>
                      <div className="col-md-8"><TextField label="Title" value={rv.title} onChange={(v) => setRv({ ...rv, title: v })} required maxLength={120} /></div>
                    </div>
                    <TextArea label="Your experience" value={rv.body} onChange={(v) => setRv({ ...rv, body: v })} required maxLength={2000} />
                    <button className="btn btn-primary btn-sm" disabled={!rv.title || !rv.body}>Post review</button>
                  </form>
                </div>
              )}
            </div>
          </div>
          <div className="col-lg-4">
            <div className="card mb-3"><div className="card-body d-grid gap-2 small">
              {c.industry_name && <div><i className="bi bi-tag me-2 text-muted" />{c.industry_name}</div>}
              {c.city_name && <div><i className="bi bi-geo-alt me-2 text-muted" />{c.city_name}</div>}
              {c.company_size && <div><i className="bi bi-people me-2 text-muted" />{c.size_label}</div>}
              {c.founded_year && <div><i className="bi bi-calendar me-2 text-muted" />Founded {c.founded_year}</div>}
              {c.website && <div><i className="bi bi-globe me-2 text-muted" /><a href={c.website} target="_blank" rel="noopener noreferrer nofollow">{c.website.replace(/^https?:\/\//, "")}</a></div>}
              {c.linkedin_url && <div><i className="bi bi-linkedin me-2 text-muted" /><a href={c.linkedin_url} target="_blank" rel="noopener noreferrer nofollow">LinkedIn</a></div>}
            </div></div>
            {c.location && (
              <div className="card mb-3 overflow-hidden">
                <Suspense fallback={<div style={{ height: 220 }} className="bg-light" />}>
                  <CompanyPinMap company={{ name: c.name, logo: c.logo, location: c.location }} />
                </Suspense>
                <div className="card-body small">
                  <div className="mb-2"><i className="bi bi-geo-alt me-2 text-muted" />{c.address || c.city_name}{!c.location.precise && <span className="text-muted"> (approximate)</span>}</div>
                  <div className="d-flex gap-2">
                    <a className="btn btn-primary btn-sm flex-grow-1" href={directionsUrl(c)} target="_blank" rel="noopener noreferrer"><i className="bi bi-sign-turn-right me-1" />Directions</a>
                    {c.is_verified && <Link className="btn btn-outline-primary btn-sm flex-grow-1" to={`/map?company=${c.slug}`}><i className="bi bi-map me-1" />Nearby companies</Link>}
                  </div>
                </div>
              </div>
            )}
            {c.branches?.length > 0 && (
              <div className="card mb-3">
                <div className="card-header">Other offices</div>
                {c.branches.map((b: any) => (
                  <div className="list-row" key={b.id}>
                    <i className="bi bi-building text-muted" />
                    <div className="flex-grow-1 min-w-0 small"><div className="fw-semibold">{b.name}</div><div className="text-muted text-truncate">{b.address}, {b.city_name}</div></div>
                    <a className="btn btn-ghost btn-sm" href={directionsUrl({ name: `${c.name} ${b.name}`, location: b.location })} target="_blank" rel="noopener noreferrer" aria-label={`Directions to ${b.name}`}><i className="bi bi-sign-turn-right" /></a>
                  </div>
                ))}
              </div>
            )}
            {user && !c.is_owner && <div className="card"><div className="card-body"><ReportBox endpoint={`/companies/${slug}/report/`} what="company" /></div></div>}
          </div>
        </div>
      </div>
    </>
  );
}
