import { useState } from "react";
import { useParams } from "react-router-dom";
import { SelectField, TextArea, TextField } from "../../components/fields";
import InternshipCard from "../../components/InternshipCard";
import ReportBox from "../../components/ReportBox";
import { useToast } from "../../components/toast";
import { Empty, ErrorState, Loading, LogoBox } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fmtDate } from "../../lib/format";
import { useApi, useDocumentTitle } from "../../lib/hooks";

function Stars({ value }: { value: number }) {
  return (
    <span className="rating" aria-label={`${value.toFixed(1)} out of 5`}>
      {[1, 2, 3, 4, 5].map((n) => <i key={n} className={`bi bi-star${value >= n ? "-fill" : value >= n - 0.5 ? "-half" : ""}`} />)}
    </span>
  );
}

export default function CompanyPublic() {
  const { slug } = useParams();
  const { user } = useAuth();
  const toast = useToast();
  const { data: c, error, loading, reload } = useApi<any>(`/companies/${slug}/`);
  const [rv, setRv] = useState({ rating: "5", title: "", body: "" });
  useDocumentTitle(c?.name || "Company");
  if (loading && !c) return <Loading />;
  if (error || !c) return <div className="container py-5"><ErrorState error={error} /></div>;

  return (
    <>
      <header className="page-header">
        <div className="container d-flex gap-3 align-items-center">
          <LogoBox src={c.logo} name={c.name} size="lg" />
          <div>
            <h1 className="h2 mb-1">{c.name} {c.is_verified && <i className="bi bi-patch-check-fill text-warning" title="Verified company" />}</h1>
            <p className="mb-0">{c.tagline}</p>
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
            <h2 className="h4 mb-3">Open internships ({c.listings.length})</h2>
            {c.listings.length ? (
              <div className="row g-3 mb-4">{c.listings.map((i: any) => <div className="col-md-6" key={i.id}><InternshipCard i={i} /></div>)}</div>
            ) : (
              <div className="card mb-4"><Empty icon="briefcase" title="No open internships right now" /></div>
            )}
            <div className="card">
              <div className="card-header d-flex justify-content-between">Student reviews {c.average_rating && <span><Stars value={c.average_rating} /> <span className="small text-muted">{c.average_rating.toFixed(1)}</span></span>}</div>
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
            {user && !c.is_owner && <div className="card"><div className="card-body"><ReportBox endpoint={`/companies/${slug}/report/`} what="company" /></div></div>}
          </div>
        </div>
      </div>
    </>
  );
}
