import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CheckField, FormError, SelectField, SubmitButton, TextArea, TextField } from "../../components/fields";
import { internshipPath } from "../../components/InternshipCard";
import { GalleryManager } from "../../components/Gallery";
import CompanyReviews from "../../components/Reviews";
import { PinPicker } from "../../components/MapView";
import { useToast } from "../../components/toast";
import { Avatar, Empty, ErrorState, Loading, LogoBox, Pagination, PillTabs, StatCard, Stars, StatusBadge } from "../../components/ui";
import { api, ApiError, downloadFile } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dayMonth, daysLeftLabel, fmtDate, fmtDateTime, fromLocalInput, timeAgo, toLocalInput } from "../../lib/format";
import { useApi, useDocumentTitle, useForm, useQueryState } from "../../lib/hooks";
import { locateMe } from "../../lib/maps";
import { useMeta } from "../../lib/meta";
import type { Interview, Paginated } from "../../lib/types";
import { SkillsInput } from "../student/Profile";

// ------------------------------------------------------------------ dashboard

export function CompanyDashboard() {
  useDocumentTitle("Employer dashboard");
  const { data: d, error, reload } = useApi<any>("/company/dashboard/");
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!d) return <Loading />;
  const c = d.company;
  return (
    <>
      <div className="card welcome mb-4"><div className="card-body p-4 d-flex flex-column flex-md-row gap-3 align-items-md-center">
        <LogoBox src={c.logo} name={c.name} size="lg" />
        <div className="flex-grow-1">
          <h1 className="h3 mb-1">{c.name} {c.is_verified && <i className="bi bi-patch-check-fill text-warning" title="Verified" />}</h1>
          <p className="mb-0">{c.is_suspended ? "Your account is suspended. Contact support." : c.is_verified ? "Your company is verified. Listings go live instantly." : d.verification_status === "pending" ? "Verification under review. You can prepare drafts meanwhile." : "Verify your company to publish internships."}</p>
        </div>
        <div className="d-flex gap-2 flex-wrap">
          {!c.is_verified && d.verification_status !== "pending" && <Link className="btn btn-outline-light" to="/company/verification">Get verified</Link>}
          <Link className="btn btn-accent" to="/company/internships/new"><i className="bi bi-plus-lg me-1" />Post internship</Link>
          <Link className="btn btn-light" to="/company/jobs/new"><i className="bi bi-briefcase me-1" />Post a job</Link>
        </div>
      </div></div>
      <div className="row g-3 mb-4">
        <div className="col-6 col-xl-3"><StatCard to="/company/internships?status=published" icon="mortarboard" num={d.stats.live_internships} label="Live internships" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/company/jobs?status=published" icon="briefcase" num={d.stats.live_jobs} label="Live jobs" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/company/applications?status=applied" icon="inbox" tone="orange" num={d.stats.new} label="New applicants" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/company/applications?status=shortlisted" icon="star" num={d.stats.shortlisted} label="Shortlisted" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/company/applications?status=selected" icon="person-check" tone="green" num={d.stats.selected} label="Selected" /></div>
      </div>
      <div className="row g-4">
        <div className="col-xl-7"><div className="card h-100">
          <div className="card-header d-flex justify-content-between">Recent applicants <Link className="small fw-normal" to="/company/applications">View all ({d.stats.applications})</Link></div>
          {d.recent_applications.length ? d.recent_applications.map((a: any) => (
            <Link key={a.id} className="list-row text-decoration-none text-reset" to={`/company/applications/${a.id}`}>
              <Avatar name={a.student_name} />
              <div className="flex-grow-1 min-w-0"><div className="fw-semibold text-truncate">{a.student_name}</div><div className="small text-muted text-truncate">{a.internship.title} · {timeAgo(a.created_at)}</div></div>
              <StatusBadge status={a.status} label={a.status_label} />
            </Link>
          )) : <Empty icon="people" title="No applicants yet" text="Applicants to your live listings will appear here." />}
        </div></div>
        <div className="col-xl-5 d-grid gap-4">
          <div className="card">
            <div className="card-header d-flex justify-content-between">Upcoming interviews <Link className="small fw-normal" to="/company/interviews">All</Link></div>
            {d.upcoming_interviews.length ? d.upcoming_interviews.map((iv: Interview) => { const dm = dayMonth(iv.scheduled_at); return (
              <Link key={iv.id} className="list-row text-decoration-none text-reset" to={`/company/applications/${iv.application_id}`}>
                <div className="date-block"><div className="d">{dm.d}</div><div className="m">{dm.m}</div></div>
                <div className="flex-grow-1 min-w-0"><div className="fw-semibold text-truncate">{iv.student_name}</div><div className="small text-muted">{fmtDateTime(iv.scheduled_at)} · {iv.response_label}</div></div>
              </Link>
            ); }) : <div className="card-body small text-muted">No interviews scheduled.</div>}
          </div>
          <div className="card">
            <div className="card-header">Live listings</div>
            {d.top_listings.length ? d.top_listings.map((i: any) => (
              <div className="list-row" key={i.id}><div className="flex-grow-1 min-w-0"><Link className="fw-semibold text-truncate d-block" to={internshipPath(i)}>{i.title}</Link><div className="small text-muted">{i.views_count} views · {daysLeftLabel(i.days_left)}</div></div>{i.kind === "job" && <span className="chip chip-orange me-1">Job</span>}<Link className="chip chip-blue text-decoration-none" to={`/company/applications?internship=${i.id}`}>{i.n_apps} applicant{i.n_apps === 1 ? "" : "s"}</Link></div>
            )) : <div className="card-body small text-muted">No live listings. <Link to="/company/internships/new">Create one</Link>.</div>}
          </div>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ profile

export function CompanyProfile() {
  useDocumentTitle("Company profile");
  const { meta } = useMeta();
  const { reloadUser } = useAuth();
  const toast = useToast();
  const { data, setData } = useApi<any>("/company/profile/");
  const f = useForm<Record<string, any>>({});
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (data) f.setValues({ ...data, industry: data.industry ?? "", city: data.city ?? "", founded_year: data.founded_year ?? "" }); /* eslint-disable-next-line */ }, [data]);
  if (!data || !meta) return <Loading />;
  const v = f.values;
  const keys = ["name", "tagline", "description", "industry", "website", "company_size", "founded_year", "city", "address", "contact_name", "contact_phone", "linkedin_url", "address_public",
    "specialization", "public_email", "public_phone", "twitter_url", "instagram_url", "facebook_url", "youtube_url"];
  const pin = v.latitude != null && v.latitude !== "" ? { lat: Number(v.latitude), lng: Number(v.longitude) } : null;
  const cityRow = meta.cities.find((c) => String(c.id) === String(v.city));
  const cityCenter = cityRow?.latitude != null ? { lat: Number(cityRow.latitude), lng: Number(cityRow.longitude) } : null;
  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-4 flex-wrap gap-2">
        <h1 className="h3 mb-0">Company profile</h1>
        <Link className="btn btn-outline-primary btn-sm" to={`/companies/${data.slug}`}><i className="bi bi-eye me-1" />View public page</Link>
      </div>
      <form className="card" noValidate onSubmit={async (e) => {
        e.preventDefault();
        const body: Record<string, any> = {};
        keys.forEach((k) => (body[k] = v[k]));
        body.industry = v.industry ? Number(v.industry) : null;
        body.city = v.city ? Number(v.city) : null;
        body.founded_year = v.founded_year ? Number(v.founded_year) : null;
        body.latitude = pin ? pin.lat.toFixed(6) : null;
        body.longitude = pin ? pin.lng.toFixed(6) : null;
        body.address_public = !!v.address_public;
        if (data.is_verified) delete body.name;
        try { setData(await f.submit(() => api("/company/profile/", { method: "PATCH", body }))); toast("Company profile updated."); reloadUser(); } catch { /* inline */ }
      }}>
        <div className="card-body">
          <FormError text={f.formError} />
          <div className="d-flex gap-3 align-items-center mb-3">
            <LogoBox src={data.logo} name={data.name} size="lg" />
            <div className="d-flex gap-2 flex-wrap">
              <input ref={fileRef} type="file" className="d-none" accept="image/png,image/jpeg,image/webp" aria-label="Upload logo" onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const fd = new FormData();
                fd.append("logo", file);
                try { setData(await api("/company/profile/logo/", { body: fd })); toast("Logo updated."); reloadUser(); }
                catch (err: any) { toast(err.fields?.logo || err.message, "danger"); }
                e.target.value = "";
              }} />
              <button type="button" className="btn btn-outline-primary btn-sm" onClick={() => fileRef.current?.click()}><i className="bi bi-upload me-1" />Upload logo</button>
              {data.logo && <button type="button" className="btn btn-ghost btn-sm" onClick={async () => setData(await api("/company/profile/logo/", { method: "DELETE" }))}>Remove</button>}
              <div className="form-text w-100">Square JPG, PNG or WebP, up to 2 MB.</div>
            </div>
          </div>
          <div className="row gx-3">
            <div className="col-md-6"><TextField label="Company name" value={v.name} onChange={(x) => f.set("name", x)} error={f.errors.name} disabled={data.is_verified} help={data.is_verified ? "Contact support to rename a verified company." : undefined} required /></div>
            <div className="col-md-6"><SelectField label="Primary industry / field" value={v.industry} onChange={(x) => f.set("industry", x)} empty="Choose…" options={meta.categories.map((c) => ({ value: String(c.id), label: c.name }))} /></div>
            <div className="col-12"><TextField label="Tagline" value={v.tagline} onChange={(x) => f.set("tagline", x)} maxLength={160} /></div>
            <div className="col-12"><TextArea label="About the company" value={v.description} onChange={(x) => f.set("description", x)} rows={6} maxLength={5000} /></div>
            <div className="col-12"><TextField label="Specialisation" value={v.specialization} onChange={(x) => f.set("specialization", x)} maxLength={200} error={f.errors.specialization} placeholder="e.g. Fintech APIs, corporate law, hospital pharmacy" /></div>
            <div className="col-md-6"><TextField label="Public contact email" type="email" value={v.public_email} onChange={(x) => f.set("public_email", x)} error={f.errors.public_email} help="Shown on your company page for candidate questions." /></div>
            <div className="col-md-6"><TextField label="Public phone" type="tel" value={v.public_phone} onChange={(x) => f.set("public_phone", x)} error={f.errors.public_phone} maxLength={16} help="Optional. Shown on your company page." /></div>
            <div className="col-md-6"><TextField label="Website" type="url" value={v.website} onChange={(x) => f.set("website", x)} error={f.errors.website} placeholder="https://" /></div>
            <div className="col-md-6"><TextField label="LinkedIn URL" type="url" value={v.linkedin_url} onChange={(x) => f.set("linkedin_url", x)} error={f.errors.linkedin_url} /></div>
            <div className="col-md-6"><TextField label="X (Twitter) URL" type="url" value={v.twitter_url} onChange={(x) => f.set("twitter_url", x)} error={f.errors.twitter_url} /></div>
            <div className="col-md-6"><TextField label="Instagram URL" type="url" value={v.instagram_url} onChange={(x) => f.set("instagram_url", x)} error={f.errors.instagram_url} /></div>
            <div className="col-md-6"><TextField label="Facebook URL" type="url" value={v.facebook_url} onChange={(x) => f.set("facebook_url", x)} error={f.errors.facebook_url} /></div>
            <div className="col-md-6"><TextField label="YouTube URL" type="url" value={v.youtube_url} onChange={(x) => f.set("youtube_url", x)} error={f.errors.youtube_url} /></div>
            <div className="col-md-4"><SelectField label="Company size" value={v.company_size} onChange={(x) => f.set("company_size", x)} empty="Choose…" options={meta.choices.company_size} /></div>
            <div className="col-md-4"><TextField label="Founded year" type="number" value={v.founded_year} onChange={(x) => f.set("founded_year", x)} error={f.errors.founded_year} /></div>
            <div className="col-md-4"><SelectField label="Headquarters city" value={v.city} onChange={(x) => f.set("city", x)} empty="Choose…" options={meta.cities.map((c) => ({ value: String(c.id), label: `${c.name}, ${c.state}` }))} /></div>
            <div className="col-12"><TextField label="Office address" value={v.address} onChange={(x) => f.set("address", x)} /></div>
            <div className="col-12 mb-3">
              <div className="d-flex justify-content-between align-items-end flex-wrap gap-2 mb-2">
                <div>
                  <div className="form-label mb-0">Office location on the map</div>
                  <div className="form-text mt-0">Click the map to drop a pin, then drag it to your entrance. Students use it for directions on the <Link to="/map">companies map</Link>.</div>
                </div>
                <div className="d-flex gap-2">
                  <button type="button" className="btn btn-outline-primary btn-sm" onClick={async () => {
                    try { const p = await locateMe(); f.setValues((x) => ({ ...x, latitude: p.lat.toFixed(6), longitude: p.lng.toFixed(6) })); }
                    catch (err: any) { toast(err.message, "danger"); }
                  }}><i className="bi bi-crosshair me-1" />Use my location</button>
                  {pin && <button type="button" className="btn btn-ghost btn-sm" onClick={() => f.setValues((x) => ({ ...x, latitude: null, longitude: null }))}>Remove pin</button>}
                </div>
              </div>
              <PinPicker value={pin} center={cityCenter} onChange={(p) => f.setValues((x) => ({ ...x, latitude: p.lat.toFixed(6), longitude: p.lng.toFixed(6) }))} />
              {f.errors.latitude && <div className="invalid-feedback d-block">{f.errors.latitude}</div>}
              <div className="form-text">{pin ? `Pinned at ${pin.lat.toFixed(5)}, ${pin.lng.toFixed(5)}.` : "No pin yet – you'll appear at your headquarters city's centre."}</div>
              <CheckField className="mt-2" label="Show the office address publicly (recommended, so students get exact directions)" checked={!!v.address_public} onChange={(x) => f.set("address_public", x)} />
            </div>
            <div className="col-md-6"><TextField label="Contact person" value={v.contact_name} onChange={(x) => f.set("contact_name", x)} /></div>
            <div className="col-md-6"><TextField label="Contact phone" type="tel" value={v.contact_phone} onChange={(x) => f.set("contact_phone", x)} /></div>
          </div>
          <SubmitButton busy={f.busy} className="btn btn-primary">Save profile</SubmitButton>
        </div>
      </form>
      <GalleryManager cover={data.cover_image} onCover={(p) => setData(p)} />
      <BranchManager />
    </>
  );
}

// ------------------------------------------------------------------ offices / branches

const EMPTY_BRANCH = { name: "", city: "", address: "", latitude: null as string | null, longitude: null as string | null };

function BranchManager() {
  const { meta } = useMeta();
  const toast = useToast();
  const { data, reload } = useApi<{ results: any[] }>("/company/branches/");
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const f = useForm<typeof EMPTY_BRANCH>(EMPTY_BRANCH);
  if (!meta) return null;
  const v = f.values;
  const pin = v.latitude ? { lat: Number(v.latitude), lng: Number(v.longitude) } : null;
  const cityRow = meta.cities.find((c) => String(c.id) === String(v.city));
  const center = cityRow?.latitude != null ? { lat: Number(cityRow.latitude), lng: Number(cityRow.longitude) } : null;
  const setPin = (p: { lat: number; lng: number }) => f.setValues((x) => ({ ...x, latitude: p.lat.toFixed(6), longitude: p.lng.toFixed(6) }));
  const open = (b?: any) => {
    f.setErrors({});
    f.setValues(b ? { name: b.name, city: String(b.city), address: b.address, latitude: String(b.location.lat), longitude: String(b.location.lng) } : EMPTY_BRANCH);
    setEditing(b ? b.id : "new");
  };
  return (
    <div className="card mt-4" id="offices">
      <div className="card-header d-flex justify-content-between align-items-center">
        <span>Other offices &amp; branches</span>
        {editing === null && <button type="button" className="btn btn-outline-primary btn-sm" onClick={() => open()}><i className="bi bi-plus-lg me-1" />Add office</button>}
      </div>
      <div className="card-body pb-0"><p className="small text-muted">Add every office where interns or employees work. Each appears on the Explore map, and you can link internships and jobs to the right office so students get directions to it.</p></div>
      {data?.results.map((b) => (
        <div className="list-row" key={b.id}>
          <i className="bi bi-building fs-5 text-muted" />
          <div className="flex-grow-1 min-w-0"><div className="fw-semibold">{b.name}</div><div className="small text-muted text-truncate">{b.address} · {b.city_name}</div></div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => open(b)} aria-label={`Edit ${b.name}`}><i className="bi bi-pencil" /></button>
          <button type="button" className="btn btn-ghost btn-sm text-danger" aria-label={`Delete ${b.name}`} onClick={async () => {
            if (!window.confirm(`Delete ${b.name}? Listings at this office keep their city.`)) return;
            try { await api(`/company/branches/${b.id}/`, { method: "DELETE" }); toast("Office removed."); reload(); } catch (e: any) { toast(e.message, "danger"); }
          }}><i className="bi bi-trash" /></button>
        </div>
      ))}
      {data && !data.results.length && editing === null && <div className="card-body small text-muted pt-0">No other offices yet.</div>}
      {editing !== null && (
        <form className="card-body border-top" noValidate onSubmit={async (e) => {
          e.preventDefault();
          const body = { ...v, city: v.city ? Number(v.city) : null };
          try {
            await f.submit(() => editing === "new" ? api("/company/branches/", { body }) : api(`/company/branches/${editing}/`, { method: "PATCH", body }));
            toast(editing === "new" ? "Office added." : "Office updated.");
            setEditing(null);
            reload();
          } catch { /* inline errors */ }
        }}>
          <FormError text={f.formError} />
          <div className="row gx-3">
            <div className="col-md-6"><TextField label="Office name" value={v.name} onChange={(x) => f.set("name", x)} error={f.errors.name} placeholder="e.g. Whitefield office" maxLength={100} required /></div>
            <div className="col-md-6"><SelectField label="City" value={v.city} onChange={(x) => f.set("city", x)} empty="Choose…" error={f.errors.city} options={meta.cities.map((c) => ({ value: String(c.id), label: `${c.name}, ${c.state}` }))} required /></div>
            <div className="col-12"><TextField label="Address" value={v.address} onChange={(x) => f.set("address", x)} error={f.errors.address} maxLength={255} required /></div>
          </div>
          <div className="d-flex justify-content-between align-items-end mb-2 flex-wrap gap-2">
            <div className="form-label mb-0">Office pin <span className="form-text">click the map, then drag the pin to the entrance</span></div>
            <button type="button" className="btn btn-outline-primary btn-sm" onClick={async () => { try { setPin(await locateMe()); } catch (err: any) { toast(err.message, "danger"); } }}><i className="bi bi-crosshair me-1" />Use my location</button>
          </div>
          <PinPicker key={editing} value={pin} center={center} onChange={setPin} />
          {f.errors.latitude && <div className="invalid-feedback d-block">{f.errors.latitude}</div>}
          <div className="d-flex gap-2 mt-3">
            <SubmitButton busy={f.busy} className="btn btn-primary">{editing === "new" ? "Add office" : "Save office"}</SubmitButton>
            <button type="button" className="btn btn-ghost" onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </form>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ verification

export function Verification() {
  useDocumentTitle("Company verification");
  const { meta } = useMeta();
  const toast = useToast();
  const { data, setData } = useApi<any>("/company/verifications/");
  const f = useForm({ legal_name: "", document_type: "", gstin: "", cin: "", official_email: "" });
  const [file, setFile] = useState<File | null>(null);
  if (!data || !meta) return <Loading />;
  return (
    <>
      <h1 className="h3 mb-1">Company verification</h1>
      <p className="text-muted mb-4">We verify every employer to protect students from fake internships. Documents are stored privately and seen only by our review team.</p>
      {data.is_verified && <div className="alert alert-success d-flex gap-2"><i className="bi bi-patch-check-fill" /><div><strong>Your company is verified.</strong> Listings go live as soon as you publish them.</div></div>}
      {!data.is_verified && data.pending && <div className="alert alert-info d-flex gap-2"><i className="bi bi-hourglass-split" /><div><strong>Under review.</strong> We'll notify you when it's done (usually within 1-2 working days).</div></div>}
      {!data.is_verified && !data.pending && (
        <form className="card mb-4" noValidate onSubmit={async (e) => {
          e.preventDefault();
          if (!file) return f.setErrors({ document: "Attach your registration document." });
          const fd = new FormData();
          Object.entries(f.values).forEach(([k, v]) => fd.append(k, v));
          fd.append("document", file);
          try { setData(await f.submit(() => api("/company/verifications/", { body: fd }))); toast("Documents submitted for review."); } catch { /* inline */ }
        }}>
          <div className="card-header">Submit documents</div>
          <div className="card-body">
            <FormError text={f.formError} />
            <div className="row gx-3">
              <div className="col-md-6"><TextField label="Registered legal name" value={f.values.legal_name} onChange={(x) => f.set("legal_name", x)} error={f.errors.legal_name} required /></div>
              <div className="col-md-6"><SelectField label="Document type" value={f.values.document_type} onChange={(x) => f.set("document_type", x)} empty="Choose…" options={meta.choices.document_type} error={f.errors.document_type} required /></div>
              <div className="col-md-6"><TextField label="GSTIN" value={f.values.gstin} onChange={(x) => f.set("gstin", x.toUpperCase())} maxLength={15} error={f.errors.gstin} help="15 characters, e.g. 27AAPFU0939F1ZV" /></div>
              <div className="col-md-6"><TextField label="CIN" value={f.values.cin} onChange={(x) => f.set("cin", x.toUpperCase())} maxLength={21} error={f.errors.cin} /></div>
              <div className="col-md-6"><TextField label="Official email" type="email" value={f.values.official_email} onChange={(x) => f.set("official_email", x)} error={f.errors.official_email} help="An address on your company's own domain." required /></div>
              <div className="col-md-6 mb-3">
                <label className="form-label" htmlFor="ver-doc">Registration document (PDF/JPG/PNG, max 4 MB) <span className="req">*</span></label>
                <input id="ver-doc" className={`form-control ${f.errors.document ? "is-invalid" : ""}`} type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                {f.errors.document && <div className="invalid-feedback d-block">{f.errors.document}</div>}
              </div>
            </div>
            <SubmitButton busy={f.busy}>Submit for verification</SubmitButton>
          </div>
        </form>
      )}
      {!!data.history.length && (
        <div className="card"><div className="card-header">History</div>
          {data.history.map((v: any) => (
            <div className="list-row" key={v.id}>
              <div className="flex-grow-1"><div className="fw-semibold">{v.document_type_label}</div><div className="small text-muted">{fmtDate(v.created_at)}{v.reviewer_notes && ` · ${v.reviewer_notes}`}</div></div>
              <span className={`badge text-bg-${v.status === "approved" ? "success" : v.status === "rejected" ? "danger" : "info"}`}>{v.status_label}</span>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ listings

export function JobListings() { return <Listings kind="job" />; }
export function JobForm() { return <ListingForm kind="job" />; }

export function Listings({ kind = "internship" }: { kind?: "internship" | "job" }) {
  const isJob = kind === "job";
  const base = isJob ? "/company/jobs" : "/company/internships";
  useDocumentTitle(isJob ? "My jobs" : "My internships");
  const { user } = useAuth();
  const toast = useToast();
  const [query, update] = useQueryState();
  const { data, reload } = useApi<Paginated<any>>("/company/internships/", { kind, status: query.status, page: query.page });
  const verified = user?.profile?.type === "company" && user.profile.is_verified;
  const act = async (id: string, action: string, confirm?: string) => {
    if (confirm && !window.confirm(confirm)) return;
    try {
      if (action === "delete") await api(`/company/internships/${id}/`, { method: "DELETE" });
      else await api(`/company/internships/${id}/${action}/`, { method: "POST" });
      toast({ delete: "Listing deleted.", publish: "Listing published.", close: "Listing closed.", pause: "Listing paused – it's hidden until you resume it.", resume: "Listing is live again." }[action] || "Listing moved to drafts.");
      reload();
    } catch (e: any) { toast(e.message, "danger"); }
  };
  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
        <h1 className="h3 mb-0">{isJob ? "Job vacancies" : "Internship listings"}</h1>
        <Link className="btn btn-accent" to={`${base}/new`}><i className="bi bi-plus-lg me-1" />{isJob ? "Post a job" : "Post internship"}</Link>
      </div>
      <div className="kind-switch mb-3" role="tablist">
        <Link role="tab" aria-selected={!isJob} className={!isJob ? "active" : ""} to="/company/internships"><i className="bi bi-mortarboard me-1" />Internships</Link>
        <Link role="tab" aria-selected={isJob} className={isJob ? "active" : ""} to="/company/jobs"><i className="bi bi-briefcase me-1" />Jobs</Link>
      </div>
      {!verified && <div className="alert alert-warning d-flex gap-2 align-items-center"><i className="bi bi-patch-exclamation" /><div className="flex-grow-1">You can create drafts now. Listings go live once your company is verified.</div><Link className="btn btn-sm btn-primary" to="/company/verification">Get verified</Link></div>}
      <PillTabs items={[{ value: "", label: "All" }, { value: "published", label: "Published" }, { value: "paused", label: "Paused" }, { value: "draft", label: "Draft" }, { value: "closed", label: "Closed" }]} value={query.status || ""} onChange={(v) => update({ status: v })} />
      <div className="card"><div className="table-responsive">
        <table className="table table-hover align-middle">
          <thead><tr><th>Title</th><th>Status</th><th>Applicants</th><th>Deadline</th><th className="text-end">Actions</th></tr></thead>
          <tbody>
            {data?.results.map((i) => (
              <tr key={i.id}>
                <td><Link className="fw-semibold" to={internshipPath(i)}>{i.title}</Link><div className="small text-muted">{i.category.name} · {i.location} · {i.stipend}</div></td>
                <td>{i.moderation === "removed" ? <span className="badge text-bg-danger">Removed</span> : i.moderation === "flagged" ? <span className="badge text-bg-warning">Under review</span> : i.status === "published" && i.days_left < 0 ? <span className="badge text-bg-secondary">Expired</span> : i.status === "published" ? <span className="badge text-bg-success">Live</span> : i.status === "paused" ? <span className="badge text-bg-warning">Paused</span> : <span className="badge text-bg-light text-capitalize">{i.status}</span>}</td>
                <td><Link to={`/company/applications?internship=${i.id}`}>{i.n_apps}</Link>{i.n_new > 0 && <span className="chip chip-orange ms-1">{i.n_new} new</span>}</td>
                <td className="small">{fmtDate(i.deadline)}</td>
                <td className="text-end text-nowrap">
                  {i.moderation !== "removed" ? (
                    <>
                      <Link className="btn btn-ghost btn-sm" to={`${base}/${i.id}/edit`} aria-label="Edit"><i className="bi bi-pencil" /></Link>
                      {i.status === "published" ? (
                        <>
                          <button className="btn btn-sm btn-ghost" onClick={() => act(i.id, "pause")} title="Hide temporarily"><i className="bi bi-pause-circle me-1" />Pause</button>
                          <button className="btn btn-sm btn-outline-primary" onClick={() => act(i.id, "close", "Close this listing? Candidates will no longer be able to apply.")}>Close</button>
                        </>
                      ) : i.status === "paused" ? (
                        <>
                          <button className="btn btn-sm btn-outline-primary" onClick={() => act(i.id, "resume")}><i className="bi bi-play-circle me-1" />Resume</button>
                          <button className="btn btn-sm btn-ghost" onClick={() => act(i.id, "close", "Close this listing? Candidates will no longer be able to apply.")}>Close</button>
                        </>
                      ) : <button className="btn btn-sm btn-outline-primary" onClick={() => act(i.id, "publish")}>Publish</button>}
                      {!i.n_apps && <button className="btn btn-ghost btn-sm text-danger" aria-label="Delete" onClick={() => act(i.id, "delete", "Delete this listing permanently?")}><i className="bi bi-trash" /></button>}
                    </>
                  ) : <span className="small text-muted" title={i.moderation_note}>{i.moderation_note.slice(0, 40)}</span>}
                </td>
              </tr>
            ))}
            {data && !data.results.length && <tr><td colSpan={5}><Empty icon="briefcase" title={isJob ? "No job vacancies yet" : "No internships yet"} text={isJob ? "Post a full-time, part-time, contract, temporary, freelance or apprenticeship role in a few minutes." : "Create your first internship listing in a few minutes."} action={<Link className="btn btn-accent" to={`${base}/new`}>{isJob ? "Post a job" : "Post internship"}</Link>} /></td></tr>}
          </tbody>
        </table>
      </div>{!data && <Loading />}</div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

const EMPTY_LISTING = {
  title: "", category: "", description: "", responsibilities: "", requirements: "", perks: "", skills: "",
  work_mode: "onsite", city: "", address: "", internship_type: "full_time", is_paid: true, stipend_min: "", stipend_max: "",
  duration_months: "", openings: 1, qualification: "any", experience: "fresher", start_date: "", deadline: "",
  salary_min: "", salary_max: "", branch: "", locations: [] as string[], department: "", working_hours: "",
  learning_outcomes: "", questions: "", show_recruiter: false,
};
const INTERNSHIP_TYPES = ["full_time", "part_time"];
const JOB_EXPERIENCE = ["fresher", "1_3", "3_plus"];
const LPA = 100000;

export function ListingForm({ kind: kindProp = "internship" }: { kind?: "internship" | "job" }) {
  const { id } = useParams();
  const { meta } = useMeta();
  const { user } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const existing = useApi<any>(id ? `/company/internships/${id}/` : null);
  const f = useForm<Record<string, any>>(EMPTY_LISTING);
  const { data: branchData } = useApi<{ results: any[] }>("/company/branches/");
  const kind: "internship" | "job" = existing.data?.kind || kindProp;
  const isJob = kind === "job";
  const base = isJob ? "/company/jobs" : "/company/internships";
  useDocumentTitle(id ? "Edit listing" : isJob ? "Post a job" : "Post internship");
  useEffect(() => {
    const d = existing.data;
    if (d) f.setValues({ ...EMPTY_LISTING, ...d, category: String(d.category_id), city: d.city_id ? String(d.city_id) : "", skills: d.skills.join(", "), start_date: d.start_date || "", stipend_min: d.stipend_min || "", stipend_max: d.stipend_max || "", duration_months: d.duration_months || "", branch: d.branch_id || "", salary_min: d.salary_min ? d.salary_min / LPA : "", salary_max: d.salary_max ? d.salary_max / LPA : "", locations: d.location_ids || [], questions: (d.questions || []).join("\n") });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [existing.data]);
  if (!meta || (id && !existing.data)) return existing.error ? <ErrorState error={existing.error} /> : <Loading />;
  const v = f.values;
  const canPublish = user?.profile?.type === "company" && user.profile.is_verified && !user.profile.is_suspended;
  const num = (x: any) => (x === "" || x == null ? 0 : Number(x));

  const save = async (publish: boolean) => {
    const body = {
      kind, branch: v.branch || null,
      salary_min: isJob ? Math.round(Number(v.salary_min || 0) * LPA) : 0, salary_max: isJob ? Math.round(Number(v.salary_max || 0) * LPA) : 0,
      title: v.title, category: v.category ? Number(v.category) : null, description: v.description, responsibilities: v.responsibilities,
      requirements: v.requirements, perks: v.perks, skills: String(v.skills).split(",").map((s) => s.trim()).filter(Boolean),
      work_mode: v.work_mode, city: v.work_mode === "remote" || !v.city ? null : Number(v.city), address: v.address,
      internship_type: v.internship_type, is_paid: isJob ? true : v.is_paid, stipend_min: !isJob && v.is_paid ? num(v.stipend_min) : 0, stipend_max: !isJob && v.is_paid ? num(v.stipend_max) : 0,
      duration_months: !isJob && v.duration_months ? Number(v.duration_months) : null, openings: num(v.openings) || 1, qualification: v.qualification,
      experience: v.experience, start_date: v.start_date || null, deadline: v.deadline || null,
      department: v.department, working_hours: v.working_hours, learning_outcomes: v.learning_outcomes, show_recruiter: !!v.show_recruiter,
      questions: String(v.questions || "").split("\n").map((q) => q.trim()).filter(Boolean),
      locations: v.work_mode === "remote" ? [] : (v.locations || []).filter((b: string) => b !== v.branch),
    };
    try {
      let obj = await f.submit(() => (id ? api(`/company/internships/${id}/`, { method: "PATCH", body }) : api("/company/internships/", { body: { ...body, publish } })));
      if (id && publish && obj.status !== "published") obj = await api(`/company/internships/${id}/publish/`, { method: "POST" });
      if (id && !publish && obj.status === "published") obj = await api(`/company/internships/${id}/unpublish/`, { method: "POST" });
      toast(obj.status === "published" ? `Your ${isJob ? "job" : "internship"} is live.` : publish && !canPublish ? "Saved as draft. It goes live once your company is verified." : "Draft saved.");
      nav(base);
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) f.setFormError(e.message);
    }
  };

  return (
    <>
      <nav aria-label="breadcrumb"><ol className="breadcrumb small"><li className="breadcrumb-item"><Link to={base}>{isJob ? "Jobs" : "Internships"}</Link></li><li className="breadcrumb-item active">{id ? "Edit" : "New"}</li></ol></nav>
      <h1 className="h3 mb-4">{id ? `Edit “${existing.data.title}”` : isJob ? "Post a job vacancy" : "Post a new internship"}</h1>
      <form noValidate onSubmit={(e) => { e.preventDefault(); save(true); }}>
        <FormError text={f.formError} />
        {Object.values(f.errors).some(Boolean) && <div className="alert alert-danger">Please fix the highlighted fields.</div>}
        <div className="card mb-4"><div className="card-header">Basics</div><div className="card-body"><div className="row gx-3">
          <div className="col-md-8"><TextField label="Title" value={v.title} onChange={(x) => f.set("title", x)} error={f.errors.title} maxLength={150} required /></div>
          <div className="col-md-4"><TextField label="Department" value={v.department} onChange={(x) => f.set("department", x)} error={f.errors.department} maxLength={100} placeholder="e.g. Engineering" /></div>
          <div className="col-md-4"><SelectField label="Category" value={v.category} onChange={(x) => f.set("category", x)} empty="Choose…" options={meta.categories.map((c) => ({ value: String(c.id), label: c.name }))} error={f.errors.category} required /></div>
          <div className="col-12"><TextArea label="Description" value={v.description} onChange={(x) => f.set("description", x)} rows={6} maxLength={8000} error={f.errors.description} required /></div>
          <div className="col-md-6"><TextArea label="Responsibilities" value={v.responsibilities} onChange={(x) => f.set("responsibilities", x)} placeholder="One per line" /></div>
          <div className="col-md-6"><TextArea label="Requirements" value={v.requirements} onChange={(x) => f.set("requirements", x)} placeholder="One per line" /></div>
          <div className="col-md-8"><SkillsInput label="Required skills" value={v.skills} onChange={(x) => f.set("skills", x)} error={f.errors.skills} /></div>
          <div className="col-md-4"><TextField label="Perks" value={v.perks} onChange={(x) => f.set("perks", x)} help="Comma separated, e.g. Certificate, PPO, Flexible hours" /></div>
          <div className="col-12"><TextArea label={isJob ? "What you'll learn & grow into" : "Learning outcomes"} value={v.learning_outcomes} onChange={(x) => f.set("learning_outcomes", x)} rows={3} maxLength={2000} placeholder="One per line, e.g. Ship features to production with code review" /></div>
        </div></div></div>
        <div className="card mb-4"><div className="card-header">Location &amp; schedule</div><div className="card-body"><div className="row gx-3">
          <div className="col-md-4"><SelectField label="Work mode" value={v.work_mode} onChange={(x) => f.set("work_mode", x)} options={meta.choices.work_mode} required /></div>
          <div className="col-md-4"><SelectField label={isJob ? "Employment type" : "Internship type"} value={v.internship_type} onChange={(x) => f.set("internship_type", x)} options={meta.choices.internship_type.filter((o) => isJob || INTERNSHIP_TYPES.includes(o.value))} required /></div>
          {!isJob && <div className="col-md-4"><TextField label="Duration (months)" type="number" min={1} max={24} value={v.duration_months} onChange={(x) => f.set("duration_months", x)} error={f.errors.duration_months} required /></div>}
          {v.work_mode !== "remote" && (
            <>
              {!!branchData?.results.length && (
                <div className="col-md-4"><SelectField label="Office" value={v.branch} onChange={(x) => f.set("branch", x)} empty="Headquarters / other" error={f.errors.branch}
                  options={branchData.results.map((b) => ({ value: b.id, label: `${b.name} (${b.city_name.split(",")[0]})` }))} help="Students get directions to this office." /></div>
              )}
              {!v.branch && (
                <>
                  <div className="col-md-4"><SelectField label="City" value={v.city} onChange={(x) => f.set("city", x)} empty="Choose a city" options={meta.cities.map((c) => ({ value: String(c.id), label: `${c.name}, ${c.state}` }))} error={f.errors.city} required /></div>
                  <div className="col-md-8"><TextField label="Address" value={v.address} onChange={(x) => f.set("address", x)} /></div>
                </>
              )}
              {(branchData?.results.length || 0) > 1 && (
                <div className="col-12 mb-3">
                  <div className="form-label">Also hiring at <span className="form-text">applicants choose one of the selected offices</span></div>
                  <div className="d-flex flex-wrap gap-3">
                    {branchData!.results.filter((b) => b.id !== v.branch).map((b) => (
                      <label key={b.id} className="form-check">
                        <input type="checkbox" className="form-check-input" checked={(v.locations || []).includes(b.id)}
                          onChange={(e) => f.set("locations", e.target.checked ? [...(v.locations || []), b.id] : (v.locations || []).filter((x: string) => x !== b.id))} />
                        <span className="form-check-label">{b.name} ({b.city_name.split(",")[0]})</span>
                      </label>
                    ))}
                  </div>
                  {f.errors.locations && <div className="invalid-feedback d-block">{f.errors.locations}</div>}
                </div>
              )}
              {!branchData?.results.length && <div className="col-12 form-text mb-3 mt-n2">Have several offices? <Link to="/company/profile#offices">Add them in your company profile</Link> and pick one here.</div>}
            </>
          )}
          <div className="col-md-4"><TextField label="Start date" type="date" value={v.start_date} onChange={(x) => f.set("start_date", x)} error={f.errors.start_date} /></div>
          <div className="col-md-4"><TextField label="Application deadline" type="date" value={v.deadline} onChange={(x) => f.set("deadline", x)} error={f.errors.deadline} required /></div>
          <div className="col-md-4"><TextField label="Openings" type="number" min={1} value={v.openings} onChange={(x) => f.set("openings", x)} error={f.errors.openings} required /></div>
          <div className="col-md-8"><TextField label="Working hours" value={v.working_hours} onChange={(x) => f.set("working_hours", x)} error={f.errors.working_hours} maxLength={120} placeholder="e.g. Mon–Fri, 10am–6pm" /></div>
        </div></div></div>
        <div className="card mb-4"><div className="card-header">{isJob ? "Salary" : "Stipend"} &amp; eligibility</div><div className="card-body"><div className="row gx-3">
          {isJob ? (
            <>
              <div className="col-md-6"><TextField label="Minimum salary (₹ LPA)" type="number" min={0} step="0.1" value={v.salary_min} onChange={(x) => f.set("salary_min", x)} error={f.errors.salary_min} help="Annual CTC in lakh per annum, e.g. 4.5" /></div>
              <div className="col-md-6"><TextField label="Maximum salary (₹ LPA)" type="number" min={0} step="0.1" value={v.salary_max} onChange={(x) => f.set("salary_max", x)} error={f.errors.salary_max} required /></div>
            </>
          ) : <div className="col-12"><CheckField label="This is a paid internship" checked={v.is_paid} onChange={(x) => f.set("is_paid", x)} /></div>}
          {!isJob && v.is_paid && (
            <>
              <div className="col-md-6"><TextField label="Minimum stipend (₹/month)" type="number" min={0} value={v.stipend_min} onChange={(x) => f.set("stipend_min", x)} error={f.errors.stipend_min} /></div>
              <div className="col-md-6"><TextField label="Maximum stipend (₹/month)" type="number" min={0} value={v.stipend_max} onChange={(x) => f.set("stipend_max", x)} error={f.errors.stipend_max} required /></div>
            </>
          )}
          <div className="col-md-6"><SelectField label="Qualification" value={v.qualification} onChange={(x) => f.set("qualification", x)} options={meta.choices.qualification} /></div>
          <div className="col-md-6"><SelectField label="Experience" value={v.experience} onChange={(x) => f.set("experience", x)} options={meta.choices.experience.filter((o) => isJob ? JOB_EXPERIENCE.includes(o.value) : !["1_3", "3_plus"].includes(o.value))} /></div>
        </div></div></div>
        <div className="card mb-4"><div className="card-header">Application</div><div className="card-body"><div className="row gx-3">
          <div className="col-12"><TextArea label="Screening questions (optional)" value={v.questions} onChange={(x) => f.set("questions", x)} rows={3} error={f.errors.questions}
            help="One question per line, up to 5. Every applicant answers them." placeholder={"Why do you want this role?\nWhen can you start?"} /></div>
          <div className="col-12"><CheckField label="Show our recruiter's name and public email on this listing" checked={!!v.show_recruiter} onChange={(x) => f.set("show_recruiter", x)} /></div>
        </div></div></div>
        <div className="d-flex gap-2 flex-wrap">
          <SubmitButton busy={f.busy} className="btn btn-accent btn-lg">{canPublish ? "Save & publish" : "Save (publish after verification)"}</SubmitButton>
          <button type="button" className="btn btn-outline-primary btn-lg" disabled={f.busy} onClick={() => save(false)}>Save as draft</button>
          <Link className="btn btn-ghost btn-lg" to={base}>Cancel</Link>
        </div>
      </form>
    </>
  );
}

// ------------------------------------------------------------------ applicants

export function Applicants() {
  useDocumentTitle("Applicants");
  const { meta } = useMeta();
  const toast = useToast();
  const [query, update] = useQueryState();
  const [q, setQ] = useState(query.q || "");
  const params = { internship: query.internship, status: query.status, kind: query.kind, q: query.q, page: query.page };
  const { data, reload } = useApi<Paginated<any>>("/company/applications/", params);
  const { data: listings } = useApi<Paginated<any>>("/company/internships/", { page_size: 100 });
  const quick = async (id: string, status: string) => {
    if (status === "rejected" && !window.confirm("Reject this applicant? They will be notified.")) return;
    try { await api(`/company/applications/${id}/status/`, { body: { status } }); toast(status === "rejected" ? "Applicant rejected." : "Applicant shortlisted."); reload(); }
    catch (e: any) { toast(e.message, "danger"); }
  };
  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
        <h1 className="h3 mb-0">Applicants</h1>
        <button className="btn btn-outline-primary btn-sm" onClick={() => downloadFile("/company/applications/", "applicants.csv", { ...params, export: "csv", page: undefined }).catch((e) => toast(e.message, "danger"))}><i className="bi bi-download me-1" />Export CSV</button>
      </div>
      <PillTabs items={[{ value: "", label: "All" }, { value: "internship", label: "Internships" }, { value: "job", label: "Jobs" }]} value={query.kind || ""} onChange={(v) => update({ kind: v, internship: "" })} />
      <form className="card mb-3" onSubmit={(e) => { e.preventDefault(); update({ q }); }}><div className="card-body row g-2 align-items-end">
        <div className="col-md-4"><TextField label="Search" className="" value={q} onChange={setQ} placeholder="Name, email or skill" /></div>
        <div className="col-md-4"><SelectField label="Listing" className="" value={query.internship || ""} onChange={(x) => update({ internship: x })} empty="All listings" options={(listings?.results || []).filter((i) => !query.kind || i.kind === query.kind).map((i) => ({ value: i.id, label: `${i.kind === "job" ? "Job · " : ""}${i.title}` }))} /></div>
        <div className="col-md-2"><SelectField label="Status" className="" value={query.status || ""} onChange={(x) => update({ status: x })} empty="Any" options={(meta?.choices.application_status || []).filter((o) => o.value !== "withdrawn")} /></div>
        <div className="col-md-2 d-grid"><button className="btn btn-primary" type="submit">Search</button></div>
      </div></form>
      <div className="card"><div className="table-responsive">
        <table className="table table-hover align-middle">
          <thead><tr><th>Candidate</th><th>Applied for</th><th>Status</th><th>Applied</th><th className="text-end">Actions</th></tr></thead>
          <tbody>
            {data?.results.map((a) => (
              <tr key={a.id}>
                <td><div className="d-flex gap-2 align-items-center"><Avatar name={a.student_name} /><div><Link className="fw-semibold" to={`/company/applications/${a.id}`}>{a.student_name}</Link><div className="small text-muted">{(a.student_headline || a.student_city || "").slice(0, 50)}</div></div></div></td>
                <td className="small">{a.internship.kind === "job" && <span className="chip chip-orange me-1">Job</span>}{a.internship.title}</td>
                <td><StatusBadge status={a.status} label={a.status_label} /></td>
                <td className="small text-nowrap">{fmtDate(a.created_at, { day: "2-digit", month: "short" })}</td>
                <td className="text-end text-nowrap">
                  <button className="btn btn-ghost btn-sm" title="Download resume" aria-label="Download resume" onClick={() => downloadFile(`/resumes/${a.resume}/download/`, "resume").catch((e) => toast(e.message, "danger"))}><i className="bi bi-download" /></button>
                  {["applied", "in_review"].includes(a.status) ? (
                    <>
                      <button className="btn btn-sm btn-outline-primary" onClick={() => quick(a.id, "shortlisted")}>Shortlist</button>
                      <button className="btn btn-sm btn-ghost text-danger" onClick={() => quick(a.id, "rejected")}>Reject</button>
                    </>
                  ) : <Link className="btn btn-sm btn-outline-primary" to={`/company/applications/${a.id}`}>Open</Link>}
                </td>
              </tr>
            ))}
            {data && !data.results.length && <tr><td colSpan={5}><Empty icon="people" title="No applicants found" text="Try a different filter, or share your listing to attract candidates." /></td></tr>}
          </tbody>
        </table>
      </div>{!data && <Loading />}</div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

function InterviewFields({ f, meta }: { f: ReturnType<typeof useForm<Record<string, any>>>; meta: any }) {
  const v = f.values;
  return (
    <>
      <TextField label="Round" value={v.round_name} onChange={(x) => f.set("round_name", x)} error={f.errors.round_name} required />
      <div className="row gx-2">
        <div className="col-7"><TextField label="Date & time (IST)" type="datetime-local" value={v.scheduled_at} onChange={(x) => f.set("scheduled_at", x)} error={f.errors.scheduled_at} required /></div>
        <div className="col-5"><TextField label="Duration (min)" type="number" min={10} max={480} value={v.duration_minutes} onChange={(x) => f.set("duration_minutes", x)} error={f.errors.duration_minutes} /></div>
      </div>
      <SelectField label="Mode" value={v.mode} onChange={(x) => f.set("mode", x)} options={meta.choices.interview_mode} />
      {v.mode === "video" && <TextField label="Meeting link" type="url" placeholder="https://meet.google.com/..." value={v.meeting_link} onChange={(x) => f.set("meeting_link", x)} error={f.errors.meeting_link} required />}
      {v.mode === "in_person" && <TextField label="Interview address" value={v.location} onChange={(x) => f.set("location", x)} error={f.errors.location} required />}
      <TextArea label="Instructions" value={v.instructions} onChange={(x) => f.set("instructions", x)} rows={3} placeholder="What should the candidate prepare?" />
    </>
  );
}

const interviewBody = (v: Record<string, any>) => ({
  round_name: v.round_name, scheduled_at: fromLocalInput(v.scheduled_at), duration_minutes: Number(v.duration_minutes) || 30,
  mode: v.mode, meeting_link: v.mode === "video" ? v.meeting_link : "", location: v.mode === "in_person" ? v.location : "", instructions: v.instructions,
});

export function ApplicantDetail() {
  const { id } = useParams();
  const { meta } = useMeta();
  const toast = useToast();
  const { data: a, error, reload } = useApi<any>(`/company/applications/${id}/`);
  const [status, setStatus] = useState({ status: "", note: "" });
  const [msg, setMsg] = useState({ subject: "", message: "" });
  const [notes, setNotes] = useState("");
  const blankInterview = { round_name: "Interview", scheduled_at: "", duration_minutes: 30, mode: "video", meeting_link: "", location: "", instructions: "" };
  const iv = useForm<Record<string, any>>(blankInterview);
  useEffect(() => { if (a) { setNotes(a.company_notes); setStatus({ status: a.allowed_statuses[0]?.value || "", note: "" }); } }, [a]);
  useDocumentTitle(a ? `${a.student_name}: ${a.internship.title}` : "Applicant");
  if (error) return <ErrorState error={error} />;
  if (!a || !meta) return <Loading />;
  const s = a.student;
  const run = async (fn: () => Promise<any>, ok: string) => { try { await fn(); toast(ok); reload(); } catch (e: any) { toast(e.message, "danger"); } };

  return (
    <>
      <Link className="small" to={`/company/applications?internship=${a.internship.id}`}><i className="bi bi-arrow-left" /> Applicants for {a.internship.title}</Link>
      <div className="card mt-3 mb-4"><div className="card-body p-4 d-flex gap-3 flex-wrap align-items-center">
        <Avatar src={s.photo} name={s.full_name} size="lg" />
        <div className="flex-grow-1">
          <h1 className="h4 mb-1">{s.full_name}</h1>
          <div className="text-muted">{s.headline}</div>
          <div className="small text-muted mt-1 d-flex flex-wrap gap-3">
            {s.city && <span><i className="bi bi-geo-alt me-1" />{s.city}</span>}
            {s.email && <span><i className="bi bi-envelope me-1" /><a href={`mailto:${s.email}`}>{s.email}</a></span>}
            {s.phone && <span><i className="bi bi-phone me-1" />{s.phone}</span>}
            {s.linkedin_url && <a href={s.linkedin_url} target="_blank" rel="noopener noreferrer nofollow"><i className="bi bi-linkedin me-1" />LinkedIn</a>}
            {s.portfolio_url && <a href={s.portfolio_url} target="_blank" rel="noopener noreferrer nofollow"><i className="bi bi-link-45deg me-1" />Portfolio</a>}
          </div>
        </div>
        <div className="text-end">
          <StatusBadge status={a.status} label={a.status_label} className="fs-6 mb-2" /><br />
          <button className="btn btn-accent btn-sm" onClick={() => downloadFile(`/resumes/${a.resume}/download/`, "resume").catch((e) => toast(e.message, "danger"))}><i className="bi bi-download me-1" />Resume</button>{" "}
          {a.resume_content_type === "application/pdf" && <button className="btn btn-outline-primary btn-sm" onClick={() => downloadFile(`/resumes/${a.resume}/download/`, "resume.pdf", { inline: 1 }, true)}>View</button>}
        </div>
      </div></div>
      <div className="row g-4">
        <div className="col-xl-7">
          {(a.cover_letter || a.availability || a.branch_name || a.answers?.length > 0) && <div className="card mb-4"><div className="card-header">Application</div><div className="card-body small">
            {a.branch_name && <p><strong>Preferred office:</strong> {a.branch_name}</p>}
            {a.answers?.map((x: any, k: number) => <div key={k} className="mb-2"><div className="fw-semibold">{x.question}</div><div className="text-pre-line">{x.answer}</div></div>)}
            {a.availability && <p><strong>Availability:</strong> {a.availability}</p>}
            {a.cover_letter && <p className="mb-0 text-pre-line">{a.cover_letter}</p>}
          </div></div>}
          <div className="card mb-4"><div className="card-header">Profile</div><div className="card-body">
            {s.bio && <p className="small text-pre-line">{s.bio}</p>}
            {!!s.skills.length && <><h2 className="section-title h6">Skills</h2><div className="d-flex flex-wrap gap-1 mb-3">{s.skills.map((k: string) => <span key={k} className="chip chip-blue">{k}</span>)}</div></>}
            <h2 className="section-title h6">Education</h2>
            {s.educations.length ? s.educations.map((e: any) => <div className="small mb-2" key={e.id}><strong>{e.degree}{e.field_of_study && `, ${e.field_of_study}`}</strong><br /><span className="text-muted">{e.institution} · {e.start_year}–{e.is_current ? "present" : e.end_year || ""}{e.grade && ` · ${e.grade}`}</span></div>) : <p className="small text-muted">Not added.</p>}
            {!!s.experiences.length && <><h2 className="section-title h6 mt-3">Experience</h2>{s.experiences.map((x: any) => <div className="small mb-2" key={x.id}><strong>{x.role}</strong>, {x.organisation}<br /><span className="text-muted">{fmtDate(x.start_date, { month: "short", year: "numeric" })} – {x.is_current ? "present" : x.end_date ? fmtDate(x.end_date, { month: "short", year: "numeric" }) : ""}</span>{x.description && <div className="text-pre-line">{x.description}</div>}</div>)}</>}
            {!!s.projects.length && <><h2 className="section-title h6 mt-3">Projects</h2>{s.projects.map((p: any) => <div className="small mb-2" key={p.id}><strong>{p.title}</strong>{p.url && <> · <a href={p.url} target="_blank" rel="noopener noreferrer nofollow">link</a></>}<div>{p.description.slice(0, 300)}</div></div>)}</>}
            {!!s.certifications.length && <><h2 className="section-title h6 mt-3">Certifications</h2>{s.certifications.map((c: any) => <div className="small mb-1" key={c.id}>{c.name} <span className="text-muted">· {c.issuer}</span></div>)}</>}
          </div></div>
          <div className="card"><div className="card-header">Interviews</div>
            {a.interviews.length ? a.interviews.map((x: Interview) => { const dm = dayMonth(x.scheduled_at); return (
              <div className="list-row flex-wrap align-items-start" key={x.id}>
                <div className="date-block"><div className="d">{dm.d}</div><div className="m">{dm.m}</div></div>
                <div className="flex-grow-1">
                  <div className="fw-semibold">{x.round_name} <span className="chip">{x.status_label}</span> <span className={`chip ${x.student_response === "accepted" ? "chip-green" : x.student_response === "declined" ? "chip-red" : "chip-orange"}`}>{x.response_label}</span></div>
                  <div className="small text-muted">{fmtDateTime(x.scheduled_at)} · {x.duration_minutes} min · {x.mode_label}</div>
                  {x.student_note && <div className="small mt-1"><i className="bi bi-chat-left-quote me-1" />{x.student_note}</div>}
                  {x.feedback && <div className="small mt-1 text-muted">Feedback: {x.feedback}</div>}
                  {["scheduled", "reschedule"].includes(x.status) && (
                    <div className="d-flex flex-wrap gap-2 mt-2">
                      <Link className="btn btn-outline-primary btn-sm" to={`/company/interviews/${x.id}/edit`}>Reschedule</Link>
                      <button className="btn btn-ghost btn-sm" onClick={() => downloadFile(`/interviews/${x.id}/calendar.ics`, "interview.ics")}><i className="bi bi-calendar-plus" /> .ics</button>
                      <button className="btn btn-ghost btn-sm text-danger" onClick={() => window.confirm("Cancel this interview?") && run(() => api(`/company/interviews/${x.id}/cancel/`, { method: "POST" }), "Interview cancelled.")}>Cancel</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => { const fb = window.prompt("Private feedback (optional)") ?? null; if (fb !== null) run(() => api(`/company/interviews/${x.id}/complete/`, { body: { feedback: fb } }), "Interview marked complete."); }}>Mark completed</button>
                    </div>
                  )}
                </div>
              </div>
            ); }) : <div className="card-body small text-muted">No interviews yet.</div>}
          </div>
        </div>
        <div className="col-xl-5">
          {!!a.allowed_statuses.length && (
            <form className="card mb-4" onSubmit={(e) => { e.preventDefault(); run(() => api(`/company/applications/${id}/status/`, { body: status }), "Status updated and candidate notified."); }}>
              <div className="card-header">Update status</div><div className="card-body">
                <SelectField label="New status" value={status.status} onChange={(x) => setStatus({ ...status, status: x })} options={a.allowed_statuses} />
                <TextArea label="Message to the student (optional)" value={status.note} onChange={(x) => setStatus({ ...status, note: x })} rows={2} maxLength={500} />
                <button className="btn btn-primary w-100">Update &amp; notify candidate</button>
              </div>
            </form>
          )}
          {a.is_active && (
            <form className="card mb-4" noValidate onSubmit={async (e) => {
              e.preventDefault();
              try { await iv.submit((v) => api("/company/interviews/", { body: { application: id, ...interviewBody(v) } })); toast("Interview scheduled and the candidate has been notified."); iv.setValues(blankInterview); reload(); } catch { /* inline */ }
            }}>
              <div className="card-header"><i className="bi bi-calendar-plus me-1" />Schedule interview</div><div className="card-body">
                <FormError text={iv.formError} />
                <InterviewFields f={iv} meta={meta} />
                <SubmitButton busy={iv.busy} className="btn btn-accent w-100">Send invitation</SubmitButton>
              </div>
            </form>
          )}
          <form className="card mb-4" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`/company/applications/${id}/message/`, { body: msg }); setMsg({ subject: "", message: "" }); }, "Message sent to the candidate."); }}>
            <div className="card-header"><i className="bi bi-chat-left-text me-1" />Message candidate</div><div className="card-body">
              <TextField label="Subject" value={msg.subject} onChange={(x) => setMsg({ ...msg, subject: x })} maxLength={120} required />
              <TextArea label="Message" value={msg.message} onChange={(x) => setMsg({ ...msg, message: x })} maxLength={2000} required />
              <button className="btn btn-outline-primary w-100" disabled={!msg.subject || !msg.message}>Send notification</button>
            </div>
          </form>
          <form className="card mb-4" onSubmit={(e) => { e.preventDefault(); run(() => api(`/company/applications/${id}/notes/`, { method: "PATCH", body: { company_notes: notes } }), "Notes saved."); }}>
            <div className="card-header"><i className="bi bi-lock me-1" />Private notes</div><div className="card-body">
              <TextArea label="Only your team sees these" value={notes} onChange={setNotes} />
              <button className="btn btn-outline-primary btn-sm">Save notes</button>
            </div>
          </form>
          <div className="card"><div className="card-header">History</div><div className="card-body">
            <ul className="timeline">{a.history.map((h: any, k: number) => <li key={k}><div className="small fw-semibold">{h.to_label}</div><div className="small text-muted">{fmtDateTime(h.created_at)}{h.changed_by && ` · ${h.changed_by}`}</div>{h.note && <div className="small">“{h.note}”</div>}</li>)}</ul>
            {!!a.other_applications.length && <div className="small text-muted mt-2">Also applied to: {a.other_applications.map((o: any, k: number) => <span key={o.id}>{k > 0 && ", "}<Link to={`/company/applications/${o.id}`}>{o.title}</Link></span>)}</div>}
          </div></div>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ interviews

export function CompanyInterviews() {
  useDocumentTitle("Interviews");
  const [query, update] = useQueryState();
  const scope = query.scope === "past" ? "past" : "upcoming";
  const { data } = useApi<Interview[]>("/company/interviews/", { scope });
  return (
    <>
      <h1 className="h3 mb-3">Interviews</h1>
      <PillTabs items={[{ value: "upcoming", label: "Upcoming" }, { value: "past", label: "Past & cancelled" }]} value={scope} onChange={(v) => update({ scope: v })} />
      <div className="card">
        {!data ? <Loading /> : data.length ? data.map((x) => { const dm = dayMonth(x.scheduled_at); return (
          <div className="list-row flex-wrap" key={x.id}>
            <div className="date-block"><div className="d">{dm.d}</div><div className="m">{dm.m}</div></div>
            <div className="flex-grow-1 min-w-0"><Link className="fw-semibold" to={`/company/applications/${x.application_id}`}>{x.student_name}</Link><div className="small text-muted">{x.internship_title} · {x.round_name} · {fmtDateTime(x.scheduled_at)} · {x.mode_label}</div></div>
            <span className={`chip ${x.student_response === "accepted" ? "chip-green" : x.status === "reschedule" ? "chip-orange" : ""}`}>{x.status === "reschedule" ? "Reschedule requested" : x.status === "scheduled" ? x.response_label : x.status_label}</span>
            {["scheduled", "reschedule"].includes(x.status) && <Link className="btn btn-outline-primary btn-sm" to={`/company/interviews/${x.id}/edit`}>Edit</Link>}
          </div>
        ); }) : <Empty icon="calendar-event" title="No interviews" text="Schedule interviews from an applicant's page." />}
      </div>
    </>
  );
}

export function InterviewEdit() {
  const { id } = useParams();
  const { meta } = useMeta();
  const nav = useNavigate();
  const toast = useToast();
  const { data } = useApi<Interview>(`/company/interviews/${id}/`);
  const f = useForm<Record<string, any>>({});
  useDocumentTitle("Edit interview");
  useEffect(() => { if (data) f.setValues({ ...data, scheduled_at: toLocalInput(data.scheduled_at) }); /* eslint-disable-next-line */ }, [data]);
  if (!data || !meta || !f.values.mode) return <Loading />;
  return (
    <>
      <Link className="small" to={`/company/applications/${data.application_id}`}><i className="bi bi-arrow-left" /> Back to applicant</Link>
      <form className="card mt-3 mw-640" noValidate onSubmit={async (e) => {
        e.preventDefault();
        try { await f.submit((v) => api(`/company/interviews/${id}/`, { method: "PATCH", body: interviewBody(v) })); toast("Interview updated and the candidate notified."); nav(`/company/applications/${data.application_id}`); } catch { /* inline */ }
      }}>
        <div className="card-header">Edit interview with {data.student_name}</div>
        <div className="card-body">
          {data.student_note && <div className="alert alert-info small"><i className="bi bi-chat-left-quote me-1" />Candidate's note: {data.student_note}</div>}
          <FormError text={f.formError} />
          <InterviewFields f={f} meta={meta} />
          <SubmitButton busy={f.busy}>Save &amp; notify candidate</SubmitButton>
        </div>
      </form>
    </>
  );
}

// ------------------------------------------------------------------ reviews & analytics

export function CompanyReviewsPage() {
  useDocumentTitle("Reviews");
  const { user } = useAuth();
  const slug = user?.profile?.type === "company" ? user.profile.slug : null;
  return (
    <>
      <h1 className="h3 mb-1">Reviews</h1>
      <p className="text-muted mb-4">What candidates say about recruiting and working with you. Reply publicly to show you listen – reviews can't be edited or removed by your company.</p>
      {slug ? <CompanyReviews slug={slug} /> : <Loading />}
    </>
  );
}

const FUNNEL: [string, string][] = [["applied", "Applied"], ["shortlisted", "Shortlisted"], ["interview", "Interviewed"], ["selected", "Selected"]];

export function CompanyAnalytics() {
  useDocumentTitle("Analytics");
  const { data, error, reload } = useApi<any>("/company/analytics/");
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  const top = Math.max(1, data.reached.applied);
  const peak = Math.max(1, ...data.weekly.map((w: any) => w.applications));
  const total = Object.values(data.funnel as Record<string, number>).reduce((a, b) => a + b, 0);
  return (
    <>
      <h1 className="h3 mb-4">Recruiting analytics</h1>
      <div className="row g-3 mb-4">
        {FUNNEL.map(([k, label]) => (
          <div className="col-6 col-md-3" key={k}><div className="card stat"><div>
            <div className="num">{data.reached[k]}</div>
            <div className="lbl">{label}{k !== "applied" && data.reached.applied ? ` · ${Math.round((100 * data.reached[k]) / top)}%` : ""}</div>
          </div></div></div>
        ))}
      </div>
      <div className="row g-4">
        <div className="col-xl-6">
          <div className="card mb-4"><div className="card-header">Hiring funnel</div><div className="card-body">
            {FUNNEL.map(([k, label]) => (
              <div className="mb-2" key={k}>
                <div className="d-flex justify-content-between small"><span>{label}</span><b>{data.reached[k]}</b></div>
                <div className="dist-bar"><span style={{ width: `${(100 * data.reached[k]) / top}%` }} /></div>
              </div>
            ))}
            <div className="small text-muted mt-2">{total} applications in total · {data.funnel.rejected} not selected · {data.funnel.withdrawn} withdrawn</div>
          </div></div>
        </div>
        <div className="col-xl-6">
          <div className="card mb-4"><div className="card-header">Applications per week (last 12 weeks)</div><div className="card-body">
            {data.weekly.length ? (
              <>
                <div className="bars" role="img" aria-label="Applications per week">
                  {data.weekly.map((w: any) => <div className="bar" key={w.week} title={`Week of ${fmtDate(w.week)}: ${w.applications}`}><span style={{ height: `${Math.max(2, (100 * w.applications) / peak)}%` }} /></div>)}
                </div>
                <div className="bars-labels mt-1">{data.weekly.map((w: any) => <span key={w.week}>{w.week.slice(5)}</span>)}</div>
              </>
            ) : <Empty icon="bar-chart" title="No applications yet" />}
          </div></div>
        </div>
      </div>
      <div className="card mb-4"><div className="card-header">Listing performance</div><div className="table-responsive">
        <table className="table align-middle mb-0">
          <thead><tr><th>Listing</th><th className="text-end">Views</th><th className="text-end">Applications</th><th className="text-end">Shortlisted+</th><th className="text-end">View → apply</th></tr></thead>
          <tbody>
            {data.listings.map((l: any) => (
              <tr key={l.id}>
                <td><Link to={`/company/applications?internship=${l.id}`} className="fw-semibold">{l.title}</Link> <span className="chip ms-1">{l.kind === "job" ? "Job" : "Internship"}</span> <span className="small text-muted text-capitalize">{l.status}</span></td>
                <td className="text-end">{l.views.toLocaleString("en-IN")}</td>
                <td className="text-end">{l.applications}</td>
                <td className="text-end">{l.shortlisted}</td>
                <td className="text-end">{l.conversion == null ? "–" : `${l.conversion}%`}</td>
              </tr>
            ))}
            {!data.listings.length && <tr><td colSpan={5}><Empty icon="briefcase" title="No listings yet" /></td></tr>}
          </tbody>
        </table>
      </div></div>
      {data.reviews.count > 0 && (
        <div className="card"><div className="card-header d-flex justify-content-between">Review ratings <Link className="small fw-normal" to="/company/reviews">All reviews</Link></div><div className="card-body">
          <div className="d-flex align-items-center gap-2 mb-3"><span className="review-avg">{data.reviews.average?.toFixed(1)}</span><Stars value={data.reviews.average || 0} /><span className="text-muted small">({data.reviews.count})</span></div>
          <div className="row g-2 small">
            {data.reviews.categories.filter((c: any) => c.average != null).map((c: any) => (
              <div className="col-md-6" key={c.key}><div className="d-flex justify-content-between"><span>{c.label}</span><b>{c.average.toFixed(1)}</b></div></div>
            ))}
          </div>
        </div></div>
      )}
    </>
  );
}
