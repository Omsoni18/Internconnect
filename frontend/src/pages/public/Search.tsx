import PlaceField from "../../components/PlaceField";
import { useEffect, useState } from "react";
import { useToast } from "../../components/toast";
import { locateMe } from "../../lib/maps";
import { Link } from "react-router-dom";
import { MultiCheck, SelectField, TextField } from "../../components/fields";
import InternshipCard from "../../components/InternshipCard";
import { Empty, ErrorState, Pagination } from "../../components/ui";
import { useApi, useDocumentTitle, useQueryState } from "../../lib/hooks";
import { useMeta } from "../../lib/meta";
import type { InternshipCard as Card, Paginated } from "../../lib/types";

const FILTER_KEYS = ["category", "skills", "company", "work_mode", "state", "district", "city", "near", "near_point", "distance", "paid",
  "stipend_min", "salary_min", "duration", "internship_type", "qualification", "experience", "deadline_within", "area"];

export default function Search({ kind = "internship" }: { kind?: "internship" | "job" }) {
  const isJob = kind === "job";
  const noun = isJob ? "job" : "internship";
  const base = isJob ? "/jobs" : "/internships";
  const { meta } = useMeta();
  const [query, update, setSp] = useQueryState();
  const { data, error, loading, reload } = useApi<Paginated<Card> & { near: { id: number; name: string } | null }>("/internships/", { ...query, kind });
  const [draft, setDraft] = useState<Record<string, any>>({});
  const [q, setQ] = useState(query.q || "");
  const [loc, setLoc] = useState(query.location || "");
  const [drawer, setDrawer] = useState(false);
  const [locating, setLocating] = useState(false);
  const toast = useToast();
  // "Near me": your position (rounded to ~100 m) is sent once so the server can measure distances.
  const nearMe = async () => {
    setLocating(true);
    try {
      const p = await locateMe();
      setDraft((d) => ({ ...d, near: "", near_point: `${p.lat.toFixed(3)},${p.lng.toFixed(3)}`, distance: d.distance || "25" }));
    } catch (e: any) { toast(`${e.message} Choose a city instead.`, "danger"); }
    finally { setLocating(false); }
  };
  const cat = meta?.categories.find((c) => c.slug === query.category);
  // From the map: only listings inside a state, district, taluka or city border.
  const { data: areaInfo } = useApi<{ name: string; level_label: string }>(query.area ? `/geo/areas/${query.area}/` : null);
  useDocumentTitle(cat ? `${cat.name} ${noun}s` : isJob ? "Search jobs" : "Search internships");

  useEffect(() => {
    const d: Record<string, any> = {};
    FILTER_KEYS.forEach((k) => (d[k] = query[k] ?? (k === "work_mode" ? [] : "")));
    d.work_mode = ([] as string[]).concat(d.work_mode || []);
    setDraft(d);
    setQ(query.q || "");
    setLoc(query.location || "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(query)]);

  const ch = meta?.choices || {};
  const set = (k: string) => (v: any) => setDraft((d) => ({ ...d, [k]: v }));
  const { data: districtData } = useApi<{ results: string[] }>(draft.state ? "/geo/districts/" : null, { state: draft.state });
  const districts = districtData?.results;
  const activeCount = FILTER_KEYS.filter((k) => query[k] && String(query[k]).length).length;

  const filters = (
    <form className="card w-100 filters" aria-label="Search filters" onSubmit={(e) => { e.preventDefault(); update(draft); setDrawer(false); }}>
      <div className="card-body">
        <SelectField label="Academic field" value={draft.category} onChange={set("category")} empty="All academic fields" options={(meta?.categories || []).map((c) => ({ value: c.slug, label: c.name }))} />
        <TextField label="Skills" value={draft.skills} onChange={set("skills")} help="Comma separated" />
        <TextField label="Company" value={draft.company} onChange={set("company")} />
        <MultiCheck label="Work mode" options={ch.work_mode || []} value={draft.work_mode || []} onChange={set("work_mode")} gridClass="d-grid gap-1" />
        <hr />
        <SelectField label="State" value={draft.state} onChange={(v) => setDraft((d) => ({ ...d, state: v, district: "", city: "" }))} empty="Any state" options={(meta?.states || []).map((s) => ({ value: s, label: s }))} />
        {draft.state && <SelectField label="District" value={draft.district} onChange={set("district")} empty="Any district" options={(districts || []).map((d) => ({ value: d, label: d }))} />}
        <PlaceField label="City, town or village" value={draft.city} onChange={(id) => setDraft((d) => ({ ...d, city: id }))} state={draft.state || undefined} placeholder="Any – type to choose" />
        {draft.near_point ? (
          <div className="mb-3">
            <div className="form-label">Distance from</div>
            <div className="d-flex align-items-center gap-2"><span className="chip"><i className="bi bi-crosshair" />Your location</span>
              <button type="button" className="btn btn-link btn-sm p-0" onClick={() => setDraft((d) => ({ ...d, near_point: "" }))}>Change</button></div>
          </div>
        ) : (
          <>
            <PlaceField label="Distance from" value={draft.near} onChange={(id) => setDraft((d) => ({ ...d, near: id }))} placeholder="Type a city, town or village" />
            <button type="button" className="btn btn-outline-primary btn-sm w-100 mb-3 mt-n2" onClick={nearMe} disabled={locating}>
              {locating ? <span className="spinner-border spinner-border-sm me-1" /> : <i className="bi bi-crosshair me-1" />}Use my location
            </button>
          </>
        )}
        <SelectField label="Distance" value={draft.distance} onChange={set("distance")} empty="Any distance" options={ch.distance || []} />
        <hr />
        {isJob ? (
          <>
            <SelectField label="Minimum salary" value={draft.salary_min} onChange={set("salary_min")} empty="Any salary" options={ch.salary_min || []} />
            <SelectField label="Employment type" value={draft.internship_type} onChange={set("internship_type")} empty="Any type" options={ch.internship_type || []} />
          </>
        ) : (
          <>
            <SelectField label="Paid / unpaid" value={draft.paid} onChange={set("paid")} empty="Paid & unpaid" options={[{ value: "paid", label: "Paid only" }, { value: "unpaid", label: "Unpaid only" }]} />
            <SelectField label="Minimum stipend" value={draft.stipend_min} onChange={set("stipend_min")} empty="Any stipend" options={ch.stipend_min || []} />
            <SelectField label="Duration" value={draft.duration} onChange={set("duration")} empty="Any duration" options={ch.duration || []} />
            <SelectField label="Internship type" value={draft.internship_type} onChange={set("internship_type")} empty="Full or part-time" options={(ch.internship_type || []).filter((o) => o.value !== "contract")} />
          </>
        )}
        <SelectField label="Qualification" value={draft.qualification} onChange={set("qualification")} empty="Any qualification" options={(ch.qualification || []).filter((o) => o.value !== "any")} />
        <SelectField label="Experience" value={draft.experience} onChange={set("experience")} empty="Any experience" options={(ch.experience || []).filter((o) => isJob ? ["fresher", "1_3", "3_plus"].includes(o.value) : !["1_3", "3_plus"].includes(o.value))} />
        <SelectField label="Application deadline" value={draft.deadline_within} onChange={set("deadline_within")} empty="Any deadline" options={ch.deadline_within || []} />
        <div className="d-grid gap-2">
          <button className="btn btn-primary" type="submit">Apply filters</button>
          <button className="btn btn-ghost" type="button" onClick={() => { setSp(new URLSearchParams()); setDrawer(false); }}>Clear all</button>
        </div>
      </div>
    </form>
  );

  return (
    <>
      <header className="page-header pb-5">
        <div className="container">
          <div className="kind-switch mb-3" role="tablist">
            <Link role="tab" aria-selected={!isJob} className={!isJob ? "active" : ""} to="/internships"><i className="bi bi-mortarboard me-1" />Internships</Link>
            <Link role="tab" aria-selected={isJob} className={isJob ? "active" : ""} to="/jobs"><i className="bi bi-briefcase me-1" />Jobs</Link>
          </div>
          <h1 className="h2 mb-3">{cat ? `${cat.name} ${noun}s` : isJob ? "Find your first job" : "Find your internship"}</h1>
          <form className="hero-search" role="search" onSubmit={(e) => { e.preventDefault(); update({ q, location: loc }); }}>
            <div className="d-flex flex-column flex-md-row">
              <label className="visually-hidden" htmlFor="s-q">Keyword</label>
              <div className="d-flex align-items-center flex-grow-1 ps-2"><i className="bi bi-search text-muted" /><input id="s-q" className="form-control" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title, skill or keyword" /></div>
              <div className="divider d-none d-md-block" />
              <label className="visually-hidden" htmlFor="s-loc">Location</label>
              <div className="d-flex align-items-center ps-2"><i className="bi bi-geo-alt text-muted" /><input id="s-loc" className="form-control" value={loc} onChange={(e) => setLoc(e.target.value)} placeholder="City, state or remote" /></div>
              <button className="btn btn-accent btn-lg m-1" type="submit">Search</button>
            </div>
          </form>
        </div>
      </header>
      <div className="container pt-4 pb-5">
        <div className="row g-4">
          <div className="col-lg-3">
            <button className="btn btn-outline-primary w-100 d-lg-none mb-2" type="button" onClick={() => setDrawer(!drawer)} aria-expanded={drawer}>
              <i className="bi bi-funnel me-1" />Filters{activeCount ? ` (${activeCount})` : ""}
            </button>
            <div className={`${drawer ? "" : "d-none"} d-lg-block`}>{filters}</div>
          </div>
          <div className="col-lg-9">
            <div className="result-bar mb-3">
              <div aria-live="polite">
                <strong>{(data?.count ?? 0).toLocaleString("en-IN")}</strong> {noun}{data?.count === 1 ? "" : "s"} found
                {data?.near && <span className="text-muted"> · distances from {data.near.name}</span>}
                {query.area && (
                  <span className="text-muted"> · inside {areaInfo ? `${areaInfo.name} (${areaInfo.level_label.toLowerCase()})` : "the chosen area"}{" "}
                    <button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={() => update({ area: "" })}>show everywhere</button>
                  </span>
                )}
              </div>
              <div className="d-flex align-items-center gap-2">
                <label htmlFor="sort" className="small text-muted text-nowrap">Sort by</label>
                <select id="sort" className="form-select form-select-sm" value={query.sort || ""} onChange={(e) => update({ sort: e.target.value })}>
                  <option value="">{query.q ? "Most relevant" : "Latest"}</option>
                  {(ch.sort || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </div>
            </div>
            {error ? (
              error.status === 400 ? <div className="alert alert-warning">Some filters are invalid. <Link to={base}>Clear filters</Link></div> : <ErrorState error={error} retry={reload} />
            ) : loading && !data ? (
              <div className="row g-3">{Array.from({ length: 6 }).map((_, i) => <div className="col-md-6 col-xxl-4" key={i}><div className="skeleton" style={{ height: 230 }} /></div>)}</div>
            ) : data && data.results.length ? (
              <>
                <div className="row g-3" style={{ opacity: loading ? 0.6 : 1 }}>
                  {data.results.map((i) => <div className="col-md-6 col-xxl-4" key={i.id}><InternshipCard i={i} /></div>)}
                </div>
                <Pagination page={data.page} pages={data.num_pages} onPage={(p) => { update({ page: p }, false); window.scrollTo(0, 0); }} />
              </>
            ) : (
              <div className="card"><Empty icon="search" title={`No ${noun}s match these filters`} text="Try removing a filter, widening the distance, or searching a broader keyword." action={<Link className="btn btn-accent" to={base}>Clear filters</Link>} /></div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
