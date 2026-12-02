import { lazy, Suspense, useState } from "react";
import { Link, useParams } from "react-router-dom";
import InternshipCard from "../../components/InternshipCard";
import ReportBox from "../../components/ReportBox";
import { PhotoGallery } from "../../components/Gallery";
import CompanyReviews from "../../components/Reviews";
import { useToast } from "../../components/toast";
import { Empty, ErrorState, Loading, LogoBox, Stars } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { mediaUrl } from "../../lib/api";
import { useApi, useDocumentTitle, useQueryState } from "../../lib/hooks";
import { directionsUrl, fmtKm, locateMe, type LatLng } from "../../lib/maps";

const CompanyPinMap = lazy(() => import("../../components/MapView").then((m) => ({ default: m.CompanyPinMap })));

type Tab = "overview" | "internships" | "jobs" | "reviews" | "locations";
const SOCIAL: [string, string, string][] = [
  ["linkedin_url", "linkedin", "LinkedIn"], ["twitter_url", "twitter-x", "X"], ["instagram_url", "instagram", "Instagram"],
  ["facebook_url", "facebook", "Facebook"], ["youtube_url", "youtube", "YouTube"],
];

export default function CompanyPublic() {
  const { slug } = useParams();
  const { user } = useAuth();
  const toast = useToast();
  const [query, update] = useQueryState();
  const [me, setMe] = useState<LatLng | null>(null);
  const [locating, setLocating] = useState(false);
  // Distances from you to each office are measured by the server (PostGIS) when you share your location.
  const { data: c, error, loading } = useApi<any>(`/companies/${slug}/`, me ? { near: `${me.lat.toFixed(3)},${me.lng.toFixed(3)}` } : {});
  useDocumentTitle(c?.name || "Company");
  if (loading && !c) return <Loading />;
  if (error || !c) return <div className="container py-5"><ErrorState error={error} /></div>;
  const interns = c.listings.filter((i: any) => i.kind !== "job");
  const jobs = c.listings.filter((i: any) => i.kind === "job");
  const tab: Tab = (["overview", "internships", "jobs", "reviews", "locations"] as Tab[]).includes(query.tab as Tab) ? (query.tab as Tab) : "overview";
  const setTab = (t: Tab) => update({ tab: t === "overview" ? "" : t }, false);
  const offices = [
    ...(c.location ? [{ id: "hq", name: "Headquarters", address: c.address || c.city_name, city_name: c.city_name, location: c.location, distance_km: c.distance_km }] : []),
    ...(c.branches || []),
  ];
  const rolesAt = (officeId: string) => c.listings.filter((i: any) => (officeId === "hq" ? !i.branch : i.branch === officeId));
  const nearMe = async () => {
    setLocating(true);
    try { setMe(await locateMe()); } catch (e: any) { toast(e.message, "danger"); } finally { setLocating(false); }
  };
  const tabs: [Tab, string, string][] = [
    ["overview", "Overview", "building"], ["internships", `Internships (${interns.length})`, "mortarboard"],
    ["jobs", `Jobs (${jobs.length})`, "briefcase"], ["reviews", `Reviews${c.review_count ? ` (${c.review_count})` : ""}`, "star"],
    ["locations", `Locations (${offices.length})`, "geo-alt"],
  ];

  const listings = (rows: any[], kind: "internship" | "job") => rows.length ? (
    <div className="row g-3 mb-4">{rows.map((i: any) => <div className="col-md-6" key={i.id}><InternshipCard i={i} /></div>)}</div>
  ) : <div className="card mb-4"><Empty icon="briefcase" title={kind === "job" ? "No open jobs right now" : "No open internships right now"} /></div>;

  return (
    <>
      <header className={`page-header ${c.cover_image ? "has-cover" : ""}`} style={c.cover_image ? { backgroundImage: `linear-gradient(180deg, rgba(7,19,40,.55), rgba(7,19,40,.85)), url(${mediaUrl(c.cover_image)})` } : undefined}>
        <div className="container d-flex gap-3 align-items-center">
          <LogoBox src={c.logo} name={c.name} size="lg" />
          <div className="min-w-0">
            <h1 className="h2 mb-1">{c.name} {c.is_verified && <i className="bi bi-patch-check-fill text-warning" title="Verified company" />}</h1>
            <p className="mb-1">{c.tagline}</p>
            {c.average_rating != null && c.review_count > 0 && (
              <div className="small d-flex align-items-center gap-1"><Stars value={c.average_rating} /> <b>{c.average_rating.toFixed(1)}</b> <span className="opacity-75">({c.review_count} review{c.review_count > 1 ? "s" : ""})</span></div>
            )}
          </div>
        </div>
      </header>
      <div className="container pull-up pb-5">
        <div className="card mb-4"><nav className="company-tabs" aria-label="Company sections">
          {tabs.map(([t, label, icon]) => (
            <button key={t} type="button" className={tab === t ? "active" : ""} aria-current={tab === t ? "page" : undefined} onClick={() => setTab(t)}>
              <i className={`bi bi-${icon} me-1`} />{label}
            </button>
          ))}
        </nav></div>
        <div className="row g-4">
          <div className="col-lg-8">
            {tab === "overview" && (
              <>
                <div className="card mb-4"><div className="card-body prose">
                  <h2 className="section-title">About</h2>
                  <p className="text-pre-line">{c.description || "This company hasn't added a description yet."}</p>
                  {c.specialization && <p className="mb-0"><b>Specialises in:</b> {c.specialization}</p>}
                </div></div>
                <PhotoGallery photos={c.photos || []} />
                {c.listings.length > 0 && (
                  <>
                    <h2 className="h5 mb-3">Latest openings</h2>
                    {listings(c.listings.slice(0, 4), "internship")}
                    {c.listings.length > 4 && <button type="button" className="btn btn-link px-0 mb-4" onClick={() => setTab(interns.length ? "internships" : "jobs")}>See all {c.listings.length} openings <i className="bi bi-arrow-right" /></button>}
                  </>
                )}
              </>
            )}
            {tab === "internships" && listings(interns, "internship")}
            {tab === "jobs" && listings(jobs, "job")}
            {tab === "reviews" && <CompanyReviews slug={c.slug} />}
            {tab === "locations" && (
              <div className="card mb-4">
                <div className="card-header d-flex align-items-center gap-2 flex-wrap">
                  <span className="flex-grow-1">{offices.length} office{offices.length === 1 ? "" : "s"}</span>
                  <button type="button" className="btn btn-sm btn-outline-primary" onClick={nearMe} disabled={locating}>
                    {locating ? <span className="spinner-border spinner-border-sm me-1" /> : <i className="bi bi-crosshair me-1" />}{me ? "Distances from you" : "Show distance from me"}
                  </button>
                </div>
                {offices.length ? offices.map((o: any) => {
                  const roles = rolesAt(o.id);
                  return (
                    <div className="list-row align-items-start" key={o.id}>
                      <i className="bi bi-building text-muted mt-1" />
                      <div className="flex-grow-1 min-w-0 small">
                        <div className="fw-semibold">{o.name}{o.distance_km != null && <span className="chip ms-2">{fmtKm(o.distance_km)} away</span>}</div>
                        <div className="text-muted">{o.address}{o.city_name && o.address !== o.city_name ? `, ${o.city_name}` : ""}{o.location && !o.location.precise && " (approximate)"}</div>
                        {o.location?.precise && <div className="text-muted">{o.location.lat.toFixed(5)}, {o.location.lng.toFixed(5)}</div>}
                        {roles.length > 0 && <div className="mt-1">{roles.map((r: any) => <Link key={r.id} className="chip chip-blue me-1 mb-1 text-decoration-none" to={`/internships/${r.id}/${r.slug}`}>{r.title}</Link>)}</div>}
                      </div>
                      <a className="btn btn-ghost btn-sm text-nowrap" href={directionsUrl({ name: `${c.name} ${o.name}`, location: o.location })} target="_blank" rel="noopener noreferrer" aria-label={`Directions to ${o.name}`}><i className="bi bi-sign-turn-right me-1" />Directions</a>
                    </div>
                  );
                }) : <Empty icon="geo-alt" title="No office locations listed" />}
              </div>
            )}
          </div>
          <div className="col-lg-4">
            <div className="card mb-3"><div className="card-body d-grid gap-2 small">
              {c.industry_name && <div><i className="bi bi-tag me-2 text-muted" />{c.industry_name}</div>}
              {c.city_name && <div><i className="bi bi-geo-alt me-2 text-muted" />Headquarters: {c.city_name}</div>}
              {c.company_size && <div><i className="bi bi-people me-2 text-muted" />{c.size_label}</div>}
              {c.founded_year && <div><i className="bi bi-calendar me-2 text-muted" />Established {c.founded_year}</div>}
              {c.website && <div><i className="bi bi-globe me-2 text-muted" /><a href={c.website} target="_blank" rel="noopener noreferrer nofollow">{c.website.replace(/^https?:\/\//, "")}</a></div>}
              {c.public_email && <div><i className="bi bi-envelope me-2 text-muted" /><a href={`mailto:${c.public_email}`}>{c.public_email}</a></div>}
              {c.public_phone && <div><i className="bi bi-telephone me-2 text-muted" /><a href={`tel:${c.public_phone}`}>{c.public_phone}</a></div>}
              {SOCIAL.some(([k]) => c[k]) && (
                <div className="d-flex gap-2 flex-wrap mt-1">
                  {SOCIAL.filter(([k]) => c[k]).map(([k, icon, label]) => (
                    <a key={k} className="btn btn-ghost btn-sm" href={c[k]} target="_blank" rel="noopener noreferrer nofollow" aria-label={label}><i className={`bi bi-${icon}`} /></a>
                  ))}
                </div>
              )}
              <div>{c.is_verified ? <span className="chip chip-green"><i className="bi bi-patch-check" />Documents verified by InternConnect</span> : <span className="chip">Not yet verified</span>}</div>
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
                    {c.is_verified && <Link className="btn btn-outline-primary btn-sm flex-grow-1" to={`/map?company=${c.slug}`}><i className="bi bi-map me-1" />On the map</Link>}
                  </div>
                  {offices.length > 1 && <button type="button" className="btn btn-link btn-sm px-0 mt-2" onClick={() => setTab("locations")}>All {offices.length} offices <i className="bi bi-arrow-right" /></button>}
                </div>
              </div>
            )}
            {user && !c.is_owner && <div className="card"><div className="card-body"><ReportBox endpoint={`/companies/${slug}/report/`} what="company" /></div></div>}
          </div>
        </div>
      </div>
    </>
  );
}
