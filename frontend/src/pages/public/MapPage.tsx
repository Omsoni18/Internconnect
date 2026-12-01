import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { CompanyMap } from "../../components/MapView";
import { useToast } from "../../components/toast";
import { ErrorState, LogoBox, Stars } from "../../components/ui";
import { useApi, useDocumentTitle, useQueryState } from "../../lib/hooks";
import { directionsUrl, distanceKm, fmtKm, locateMe, type LatLng, type MapCompany } from "../../lib/maps";
import { useMeta } from "../../lib/meta";

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;
const stipend = (i: MapCompany["internships"][number]) =>
  !i.stipend_max ? "Unpaid" : i.stipend_min && i.stipend_min !== i.stipend_max ? `${inr(i.stipend_min)} – ${inr(i.stipend_max)}` : inr(i.stipend_max);
const MODE: Record<string, string> = { onsite: "On-site", remote: "Remote", hybrid: "Hybrid" };

function Rating({ c }: { c: MapCompany }) {
  if (!c.review_count || c.average_rating == null) return <span className="small text-muted">No reviews yet</span>;
  return (
    <span className="small d-inline-flex align-items-center gap-1">
      <Stars value={c.average_rating} />
      <b>{c.average_rating.toFixed(1)}</b>
      <span className="text-muted">({c.review_count} review{c.review_count > 1 ? "s" : ""})</span>
    </span>
  );
}

function CompanyRow({ c, me, onClick }: { c: MapCompany; me: LatLng | null; onClick: () => void }) {
  return (
    <button type="button" className="map-row" onClick={onClick}>
      <LogoBox src={c.logo} name={c.name} />
      <span className="min-w-0 flex-grow-1 text-start">
        <span className="d-block fw-semibold text-truncate">{c.name}</span>
        <span className="d-block small text-muted text-truncate">
          {[c.industry_name, c.city_name?.split(",")[0]].filter(Boolean).join(" · ")}
          {me && <> · {fmtKm(distanceKm(me, c.location))}</>}
        </span>
        <Rating c={c} />
      </span>
      <span className={`map-row-count ${c.open_count ? "" : "zero"}`}>
        <b>{c.open_count}</b><small>open</small>
      </span>
    </button>
  );
}

function CompanyPanel({ c, me, onClose }: { c: MapCompany; me: LatLng | null; onClose: () => void }) {
  return (
    <div className="map-detail">
      <div className="d-flex gap-3 align-items-start">
        <LogoBox src={c.logo} name={c.name} size="lg" />
        <div className="min-w-0 flex-grow-1">
          <h2 className="h5 mb-1">{c.name} <i className="bi bi-patch-check-fill text-warning" title="Verified company" /></h2>
          <Rating c={c} />
          <div className="small text-muted mt-1">{[c.industry_name, c.city_name].filter(Boolean).join(" · ")}</div>
        </div>
        <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close"><i className="bi bi-x-lg" /></button>
      </div>
      {c.tagline && <p className="small mt-3 mb-0">{c.tagline}</p>}
      <div className="small mt-3 d-grid gap-1">
        <div><i className="bi bi-geo-alt me-2 text-muted" />
          {c.address || c.city_name}
          {!c.location.precise && <span className="text-muted"> (approximate – city centre)</span>}
        </div>
        {me && <div><i className="bi bi-signpost-split me-2 text-muted" />{fmtKm(distanceKm(me, c.location))} from you (straight line)</div>}
      </div>
      <div className="d-flex gap-2 mt-3">
        <a className="btn btn-primary flex-grow-1" href={directionsUrl(c)} target="_blank" rel="noopener noreferrer">
          <i className="bi bi-sign-turn-right me-1" />Directions
        </a>
        <Link className="btn btn-outline-primary flex-grow-1" to={`/companies/${c.slug}`}>
          <i className="bi bi-building me-1" />Company profile
        </Link>
      </div>
      <h3 className="h6 mt-4 mb-2">Open internships ({c.open_count})</h3>
      {c.internships.length ? (
        <div className="d-grid gap-2">
          {c.internships.map((i) => (
            <Link key={i.id} to={`/internships/${i.id}/${i.slug}`} className="map-intern">
              <span className="fw-semibold d-block">{i.title}</span>
              <span className="small text-muted">{i.category} · {MODE[i.work_mode] || i.work_mode} · <span className="stipend">{stipend(i)}</span></span>
            </Link>
          ))}
          {c.open_count > c.internships.length && (
            <Link className="small fw-semibold" to={`/companies/${c.slug}`}>See all {c.open_count} internships <i className="bi bi-arrow-right" /></Link>
          )}
        </div>
      ) : (
        <p className="small text-muted mb-0">No open internships right now. Check the company profile for reviews and future roles.</p>
      )}
    </div>
  );
}

export default function MapPage() {
  useDocumentTitle("Companies map");
  const { meta } = useMeta();
  const toast = useToast();
  const [query, update] = useQueryState();
  const params = { q: query.q || "", category: query.category || "", hiring: query.hiring || "" };
  const { data, error, loading, reload } = useApi<{ count: number; results: MapCompany[] }>("/companies/map/", params);
  const [q, setQ] = useState(params.q);
  const [me, setMe] = useState<LatLng | null>(null);
  const [locating, setLocating] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);

  // Debounced search box -> URL.
  useEffect(() => {
    const t = setTimeout(() => { if (q !== params.q) update({ q }); }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  const companies = useMemo(() => {
    const list = data?.results || [];
    return me ? [...list].sort((a, b) => distanceKm(me, a.location) - distanceKm(me, b.location)) : list;
  }, [data, me]);
  const selected = companies.find((c) => c.slug === query.company) || null;
  const select = (slug: string | null) => update({ company: slug || "" }, false);

  const nearMe = async () => {
    setLocating(true);
    try { setMe(await locateMe()); } catch (e: any) { toast(e.message, "danger"); } finally { setLocating(false); }
  };

  return (
    <div className={`map-shell ${selected ? "has-selection" : ""} ${sheetOpen ? "sheet-open" : ""}`}>
      <aside className="map-side">
        <div className="map-toolbar">
          <div className="input-group">
            <span className="input-group-text bg-white"><i className="bi bi-search" /></span>
            <input className="form-control" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Company, field or industry" aria-label="Search companies" />
          </div>
          <div className="map-filters d-flex gap-2 mt-2">
            <select className="form-select form-select-sm flex-grow-1" value={params.category} onChange={(e) => update({ category: e.target.value })} aria-label="Field">
              <option value="">All fields</option>
              {meta?.categories.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
            </select>
            <button type="button" className={`btn btn-sm ${params.hiring ? "btn-primary" : "btn-outline-primary"}`} aria-pressed={!!params.hiring} onClick={() => update({ hiring: params.hiring ? "" : "1" })}>
              <i className="bi bi-briefcase me-1" />Hiring now
            </button>
            <button type="button" className={`btn btn-sm ${me ? "btn-primary" : "btn-outline-primary"}`} onClick={nearMe} disabled={locating}>
              {locating ? <span className="spinner-border spinner-border-sm me-1" /> : <i className="bi bi-crosshair me-1" />}Near me
            </button>
          </div>
        </div>

        {selected ? (
          <CompanyPanel c={selected} me={me} onClose={() => select(null)} />
        ) : (
          <div className="map-list">
            <button type="button" className="map-list-head" onClick={() => setSheetOpen(!sheetOpen)} aria-expanded={sheetOpen}>
              <span className="sheet-grip" aria-hidden="true" />
              <span>{loading && !data ? "Loading companies…" : `${companies.length} verified compan${companies.length === 1 ? "y" : "ies"}${me ? " · nearest first" : ""}`}</span>
            </button>
            {error ? <ErrorState error={error} retry={reload} /> : (
              <div className="map-list-body">
                {companies.map((c) => <CompanyRow key={c.id} c={c} me={me} onClick={() => { select(c.slug); setSheetOpen(false); }} />)}
                {data && !companies.length && (
                  <div className="p-4 text-center small text-muted">
                    <i className="bi bi-geo fs-3 d-block mb-2" />
                    No verified companies match these filters yet.
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </aside>
      <div className="map-main">
        <CompanyMap companies={companies} selectedId={selected?.id || null} onSelect={(id) => {
          const c = companies.find((x) => x.id === id);
          if (c) select(c.slug);
        }} me={me} fitKey={`${params.q}|${params.category}|${params.hiring}|${!!data}|${me ? "me" : ""}`} />
      </div>
    </div>
  );
}
