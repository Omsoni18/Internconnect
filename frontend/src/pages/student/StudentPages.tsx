import { FavouriteCompanies, SavedLists, SavedRoutes } from "./SavedPlaces";
import PlaceField from "../../components/PlaceField";
import { useEffect, useRef, useState, Fragment } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { CheckField, FormError, MultiCheck, SelectField, SubmitButton, TextArea, TextField } from "../../components/fields";
import { internshipPath } from "../../components/InternshipCard";
import { useToast } from "../../components/toast";
import { Empty, ErrorState, Loading, LogoBox, Pagination, PillTabs, StatusBadge } from "../../components/ui";
import { api, ApiError, downloadFile } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dayMonth, daysLeftLabel, fileSize, fmtDate, fmtDateTime } from "../../lib/format";
import { useApi, useDocumentTitle, useForm, useQueryState } from "../../lib/hooks";
import { useMeta } from "../../lib/meta";
import type { Interview, Paginated, Resume } from "../../lib/types";

/** Same list the server accepts (backend/core/validators.py RESUME_MIME_TYPES). */
const RESUME_ACCEPT = ".pdf,.doc,.docx,.odt,.rtf,.txt,.ppt,.pptx,.odp";

// ------------------------------------------------------------------ preferences

export function Preferences() {
  useDocumentTitle("Internship preferences");
  const { meta } = useMeta();
  const toast = useToast();
  const nav = useNavigate();
  const { data } = useApi<any>("/student/profile/");
  const f = useForm<Record<string, any>>({});
  useEffect(() => {
    if (data) f.setValues({
      preferred_categories: data.preferred_categories, preferred_city: data.preferred_city ?? "", search_radius_km: data.search_radius_km,
      preferred_work_modes: data.preferred_work_modes, preferred_duration_months: data.preferred_duration_months ?? "",
      paid_preference: data.paid_preference, expected_stipend: data.expected_stipend ?? "", available_from: data.available_from ?? "",
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);
  if (!data || !meta) return <Loading />;
  const v = f.values;
  const num = (x: any) => (x === "" || x == null ? null : Number(x));
  return (
    <>
      <h1 className="h3 mb-1">Internship preferences</h1>
      <p className="text-muted mb-4">We use these to recommend internships and to set your default search location.</p>
      <form className="card" noValidate onSubmit={async (e) => {
        e.preventDefault();
        try {
          await f.submit(() => api("/student/profile/", { method: "PATCH", body: {
            preferred_categories: v.preferred_categories, preferred_city: num(v.preferred_city), search_radius_km: num(v.search_radius_km) ?? 25,
            preferred_work_modes: v.preferred_work_modes, preferred_duration_months: num(v.preferred_duration_months),
            paid_preference: v.paid_preference, expected_stipend: num(v.expected_stipend), available_from: v.available_from || null,
          } }));
          toast("Preferences saved. Recommendations updated.");
          nav("/student/dashboard");
        } catch { /* inline */ }
      }}>
        <div className="card-body">
          <FormError text={f.formError} />
          <MultiCheck label="Preferred internship fields" options={meta.categories.map((c) => ({ value: String(c.id), label: c.name }))} value={v.preferred_categories || []} onChange={(x) => f.set("preferred_categories", x)} error={f.errors.preferred_categories} />
          <div className="row gx-3">
            <div className="col-md-6"><PlaceField label="Preferred city or town" value={v.preferred_city} onChange={(x) => f.set("preferred_city", x)} placeholder="Any – type to choose" error={f.errors.preferred_city} /></div>
            <div className="col-md-6"><TextField label="Include nearby locations within (km)" type="number" min={1} max={500} value={v.search_radius_km} onChange={(x) => f.set("search_radius_km", x)} error={f.errors.search_radius_km} /></div>
            <div className="col-md-6"><MultiCheck label="Work mode" options={meta.choices.work_mode} value={v.preferred_work_modes || []} onChange={(x) => f.set("preferred_work_modes", x)} gridClass="d-flex gap-4 flex-wrap" /></div>
            <div className="col-md-6"><SelectField label="Paid or unpaid" value={v.paid_preference} onChange={(x) => f.set("paid_preference", x)} options={meta.choices.paid_preference} /></div>
            <div className="col-md-4"><TextField label="Preferred duration (months)" type="number" min={1} max={24} value={v.preferred_duration_months} onChange={(x) => f.set("preferred_duration_months", x)} error={f.errors.preferred_duration_months} /></div>
            <div className="col-md-4"><TextField label="Expected stipend (₹/month)" type="number" min={0} value={v.expected_stipend} onChange={(x) => f.set("expected_stipend", x)} error={f.errors.expected_stipend} /></div>
            <div className="col-md-4"><TextField label="Available to join from" type="date" value={v.available_from} onChange={(x) => f.set("available_from", x)} /></div>
          </div>
          <SubmitButton busy={f.busy}>Save preferences</SubmitButton>
        </div>
      </form>
      <MyPlaces />
    </>
  );
}

/** Home and college: quick starting points for distances and directions on the map. Visible only to you. */
function MyPlaces() {
  const toast = useToast();
  const { data, reload } = useApi<any>("/student/profile/");
  if (!data) return null;
  const save = async (place: "home" | "college", p: { name: string; lat: number; lng: number } | null) => {
    try {
      await api("/student/profile/", { method: "PATCH", body: p
        ? { [`${place}_label`]: p.name, [`${place}_lat`]: p.lat.toFixed(6), [`${place}_lng`]: p.lng.toFixed(6) }
        : { [`${place}_lat`]: null, [`${place}_lng`]: null } });
      toast(p ? `${place === "home" ? "Home" : "College"} saved.` : "Removed.");
      reload();
    } catch (e: any) { toast(e.message, "danger"); }
  };
  return (
    <div className="card mt-4">
      <div className="card-header">My places</div>
      <div className="card-body">
        <p className="small text-muted">Used as one-tap starting points on the map. Only you can see them.</p>
        <div className="row gx-3">
          {(["home", "college"] as const).map((k) => (
            <div className="col-md-6" key={k}>
              {data[`${k}_lat`] ? (
                <div className="mb-3">
                  <div className="form-label">{k === "home" ? "Home area" : "College"}</div>
                  <div className="d-flex align-items-center gap-2">
                    <i className={`bi bi-${k === "home" ? "house-door" : "mortarboard"} text-muted`} />
                    <span className="flex-grow-1">{data[`${k}_label`] || "Saved place"}</span>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => save(k, null)}>Remove</button>
                  </div>
                </div>
              ) : (
                <PlaceField label={k === "home" ? "Home area" : "College"} withMapResults value=""
                  placeholder={k === "home" ? "e.g. Alkapuri, Vadodara" : "e.g. MSU Baroda"}
                  onChange={(_id, p) => { if (p) save(k, { name: p.name, lat: p.lat, lng: p.lng }); }} />
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ resumes

export function Resumes() {
  useDocumentTitle("Resumes");
  const toast = useToast();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const { data, reload } = useApi<Resume[]>("/student/resumes/");
  const [title, setTitle] = useState("My resume");
  const [file, setFile] = useState<File | null>(null);
  const [isDefault, setIsDefault] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const act = async (fn: () => Promise<any>) => { try { await fn(); reload(); } catch (e: any) { toast(e.message, "danger"); } };

  return (
    <>
      <h1 className="h3 mb-1">Resumes</h1>
      <p className="text-muted mb-4">Keep up to 5 resumes and pick the right one for each application. Files are private: only companies you apply to can download them.</p>
      <div className="row g-4">
        <div className="col-lg-7">
          <div className="card">
            <div className="card-header">Your resumes</div>
            {data?.map((r) => (
              <div className="list-row" key={r.id}>
                <i className={`bi bi-file-earmark-${r.content_type === "application/pdf" ? "pdf" : "word"} fs-3 text-danger`} />
                <div className="flex-grow-1 min-w-0">
                  <div className="fw-semibold text-truncate">{r.title} {r.is_default && <span className="chip chip-orange ms-1">Default</span>}</div>
                  <div className="small text-muted text-truncate">{r.original_filename} · {fileSize(r.size)} · {fmtDate(r.created_at)}</div>
                </div>
                <button className="btn btn-ghost btn-sm" aria-label={`Download ${r.title}`} onClick={() => act(() => downloadFile(`/resumes/${r.id}/download/`, r.original_filename))}><i className="bi bi-download" /></button>
                {!r.is_default && <button className="btn btn-ghost btn-sm" title="Make default" aria-label="Make default" onClick={() => act(() => api(`/student/resumes/${r.id}/default/`, { method: "POST" }))}><i className="bi bi-star" /></button>}
                <button className="btn btn-ghost btn-sm text-danger" aria-label={`Delete ${r.title}`} onClick={() => window.confirm("Delete this resume?") && act(() => api(`/student/resumes/${r.id}/`, { method: "DELETE" }))}><i className="bi bi-trash" /></button>
              </div>
            ))}
            {data && !data.length && <Empty icon="file-earmark-person" title="No resumes yet" text="Upload a resume or portfolio (PDF, Word, slides and more) to start applying." />}
          </div>
        </div>
        <div className="col-lg-5">
          <form className="card" noValidate onSubmit={async (e) => {
            e.preventDefault();
            if (!file) return setErr("Choose a file to upload.");
            setBusy(true);
            setErr("");
            const fd = new FormData();
            fd.append("title", title);
            fd.append("file", file);
            fd.append("is_default", String(isDefault));
            try {
              await api("/student/resumes/", { body: fd });
              toast("Resume uploaded.");
              setFile(null);
              if (fileRef.current) fileRef.current.value = "";
              const next = sp.get("next");
              if (next?.startsWith("/")) nav(next);
              else reload();
            } catch (e2) {
              const ae = e2 as ApiError;
              setErr(ae.fields.file || ae.message);
            } finally {
              setBusy(false);
            }
          }}>
            <div className="card-header">Upload a resume</div>
            <div className="card-body">
              <TextField label="Title" value={title} onChange={setTitle} maxLength={100} required />
              <div className="mb-3">
                <label className="form-label" htmlFor="resume-file">Resume or portfolio file <span className="req">*</span></label>
                <input ref={fileRef} id="resume-file" aria-describedby="resume-file-help" className={`form-control ${err ? "is-invalid" : ""}`} type="file" accept={RESUME_ACCEPT} onChange={(e) => setFile(e.target.files?.[0] || null)} />
                <div id="resume-file-help" className="form-text">Documents: PDF, DOC, DOCX, ODT, RTF, TXT. Portfolio slides: PPT, PPTX, ODP. Max 4 MB.</div>
                {err && <div className="invalid-feedback d-block">{err}</div>}
              </div>
              <CheckField label="Use as my default resume" checked={isDefault} onChange={setIsDefault} />
              <SubmitButton busy={busy} className="btn btn-accent w-100"><i className="bi bi-upload me-1" />Upload</SubmitButton>
            </div>
          </form>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ saved

export function Saved() {
  const [query, update] = useQueryState();
  const tab = ["companies", "lists", "routes"].includes(query.tab) ? query.tab : "opportunities";
  useDocumentTitle("Saved");
  return (
    <>
      <h1 className="h3 mb-3">Saved</h1>
      <div className="kind-switch mb-3 flex-wrap" role="tablist" aria-label="Saved items">
        {[["opportunities", "Internships & jobs"], ["companies", "Companies"], ["lists", "Lists"], ["routes", "Routes"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => update({ tab: k === "opportunities" ? "" : k, kind: "", page: "" })}>{l}</button>
        ))}
      </div>
      {tab === "companies" ? <FavouriteCompanies /> : tab === "lists" ? <SavedLists /> : tab === "routes" ? <SavedRoutes /> : <SavedOpportunities />}
    </>
  );
}

function SavedOpportunities() {
  const [query, update] = useQueryState();
  const { data, reload } = useApi<Paginated<any>>("/student/saved/", { page: query.page, kind: query.kind });
  if (!data) return <Loading />;
  return (
    <>
      <div className="kind-switch mb-3" role="tablist" aria-label="Kind">
        {[["", "All"], ["internship", "Internships"], ["job", "Jobs"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={(query.kind || "") === k} className={(query.kind || "") === k ? "active" : ""} onClick={() => update({ kind: k })}>{l}</button>
        ))}
      </div>

      {data.results.length ? (
        <>
          <div className="card">
            {data.results.map((i) => (
              <div className="list-row flex-wrap" key={i.id}>
                <LogoBox src={i.company.logo} name={i.company.name} />
                <div className="flex-grow-1 min-w-0">
                  {i.is_live ? <Link className="fw-semibold" to={internshipPath(i)}>{i.title}</Link> : <><span className="fw-semibold">{i.title}</span> <span className="chip chip-red">No longer accepting</span></>}
                  <div className="small text-muted">{i.company.name} · {i.location} · {i.stipend} · {daysLeftLabel(i.days_left)}</div>
                </div>
                {i.applied ? <span className="chip chip-green">Applied</span> : i.is_live && <Link className="btn btn-accent btn-sm" to={`/internships/${i.id}/apply`}>Apply</Link>}
                <button className="btn btn-ghost btn-sm" aria-label="Remove from saved" onClick={async () => { await api(`/internships/${i.id}/save/`, { method: "POST" }); reload(); }}><i className="bi bi-x-lg" /></button>
              </div>
            ))}
          </div>
          <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />
        </>
      ) : (
        <div className="card"><Empty icon="bookmark" title="Nothing saved yet" text="Tap the bookmark on any internship to save it for later." action={<Link className="btn btn-accent" to="/internships">Browse internships</Link>} /></div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ apply

export function Apply() {
  const { id } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const { data: i, error } = useApi<any>(`/internships/${id}/`);
  const { data: resumes } = useApi<Resume[]>("/student/resumes/");
  const { data: profile } = useApi<any>("/student/profile/");
  const f = useForm<{ resume: string; cover_letter: string; availability: string; confirm: boolean; branch: string; answers: string[] }>(
    { resume: "", cover_letter: "", availability: "", confirm: false, branch: "", answers: [] });
  useDocumentTitle(i ? `Apply: ${i.title}` : "Apply");
  useEffect(() => {
    if (resumes?.length && !f.values.resume) f.set("resume", (resumes.find((r) => r.is_default) || resumes[0]).id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumes]);
  if (error) return <div className="container py-5"><ErrorState error={error} /></div>;
  if (!i || !resumes) return <Loading />;
  if (i.application) return <Navigate to={`/applications/${i.application.id}`} replace />;
  if (!resumes.length) return <Navigate to={`/student/resumes?next=${encodeURIComponent(`/internships/${id}/apply`)}`} replace />;

  return (
    <div className="container py-4 py-lg-5">
      <div className="mw-760 mx-auto">
        <Link className="small" to={internshipPath(i)}><i className="bi bi-arrow-left" /> Back to listing</Link>
        <div className="card mt-3"><div className="card-body p-4">
          <div className="d-flex gap-3 align-items-center mb-4">
            <LogoBox src={i.company.logo} name={i.company.name} />
            <div><div className="eyebrow">Applying for</div><h1 className="h4 mb-0">{i.title}</h1><div className="text-muted small">{i.company.name} · {i.location} · {i.stipend}</div></div>
          </div>
          {profile && profile.completion < 70 && <div className="alert alert-warning small">Your profile is {profile.completion}% complete. Companies see your profile with your application. <Link to="/student/profile">Complete it first</Link> for better chances.</div>}
          <form noValidate onSubmit={async (e) => {
            e.preventDefault();
            if (!f.values.confirm) return f.setErrors({ confirm: "Please confirm before submitting." });
            try {
              const app = await f.submit((v) => api("/applications/", { body: {
                internship: id, resume: v.resume, cover_letter: v.cover_letter, availability: v.availability,
                branch: v.branch || null, answers: (i.questions || []).map((_: string, k: number) => v.answers[k] || ""),
              } }));
              toast(`Application sent to ${i.company.name}. Good luck!`);
              nav(`/applications/${app.id}`);
            } catch { /* inline */ }
          }}>
            <FormError text={f.formError} />
            <fieldset className="mb-3">
              <legend className="form-label fs-6">Choose a resume <span className="req">*</span></legend>
              <div className="d-grid gap-2">
                {resumes.map((r) => (
                  <label key={r.id} className="d-flex align-items-center gap-2 border rounded-3 p-2 px-3 cursor-pointer">
                    <input type="radio" className="form-check-input m-0" name="resume" checked={f.values.resume === r.id} onChange={() => f.set("resume", r.id)} />
                    <i className="bi bi-file-earmark-text text-muted" /><span>{r.title}</span>
                  </label>
                ))}
              </div>
              {f.errors.resume && <div className="invalid-feedback d-block">{f.errors.resume}</div>}
              <div className="form-text"><Link to={`/student/resumes?next=${encodeURIComponent(`/internships/${id}/apply`)}`}>Upload a different resume</Link></div>
            </fieldset>
            {(i.offices?.length || 0) > 1 && (
              <fieldset className="mb-3">
                <legend className="form-label fs-6">Which office would you like to work at? <span className="req">*</span></legend>
                <div className="d-grid gap-2">
                  {i.offices.map((o: any) => (
                    <label key={o.id} className="d-flex align-items-center gap-2 border rounded-3 p-2 px-3 cursor-pointer">
                      <input type="radio" className="form-check-input m-0" name="branch" checked={f.values.branch === o.id} onChange={() => f.set("branch", o.id)} />
                      <span><b>{o.name}</b><small className="d-block text-muted">{o.address}, {o.city_name}</small></span>
                    </label>
                  ))}
                </div>
                {f.errors.branch && <div className="invalid-feedback d-block">{f.errors.branch}</div>}
              </fieldset>
            )}
            {(i.questions || []).map((q: string, k: number) => (
              <TextArea key={k} label={q} required rows={3} maxLength={1500} value={f.values.answers[k] || ""}
                onChange={(v) => { const a = [...f.values.answers]; a[k] = v; f.set("answers", a); }}
                error={k === 0 ? f.errors.answers : undefined} />
            ))}
            <TextArea label="Cover letter" value={f.values.cover_letter} onChange={(v) => f.set("cover_letter", v)} rows={6} maxLength={3000} placeholder="Why are you a good fit for this role?" error={f.errors.cover_letter} />
            <TextField label="When can you join?" value={f.values.availability} onChange={(v) => f.set("availability", v)} maxLength={200} placeholder="e.g. Immediately / From 1 June" />
            <CheckField label="I confirm the information in my profile and resume is accurate." checked={f.values.confirm} onChange={(v) => f.set("confirm", v)} error={f.errors.confirm} />
            <SubmitButton busy={f.busy} className="btn btn-accent btn-lg w-100">Submit application</SubmitButton>
          </form>
        </div></div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ applications

export function MyApplications() {
  useDocumentTitle("My applications");
  const { meta } = useMeta();
  const [query, update] = useQueryState();
  const { data } = useApi<Paginated<any>>("/applications/", { status: query.status, page: query.page, kind: query.kind });
  const tabs = [{ value: "", label: "All" }, { value: "active", label: "Active" }, ...(meta?.choices.application_status || [])];
  return (
    <>
      <h1 className="h3 mb-3">My applications</h1>
      <div className="kind-switch mb-3" role="tablist">
        {[["", "All"], ["internship", "Internships"], ["job", "Jobs"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={(query.kind || "") === k} className={(query.kind || "") === k ? "active" : ""} onClick={() => update({ kind: k })}>{l}</button>
        ))}
      </div>

      <PillTabs items={tabs} value={query.status || ""} onChange={(v) => update({ status: v })} />
      <div className="card">
        {!data ? <Loading /> : data.results.length ? data.results.map((a) => (
          <Link key={a.id} className="list-row text-decoration-none text-reset flex-wrap" to={`/applications/${a.id}`}>
            <LogoBox src={a.internship.company_logo} name={a.internship.company_name} />
            <div className="flex-grow-1 min-w-0"><div className="fw-semibold text-truncate">{a.internship.title}{a.internship.kind === "job" && <span className="chip chip-orange ms-2">Job</span>}</div><div className="small text-muted">{a.internship.company_name} · {a.internship.location} · Applied {fmtDate(a.created_at)}</div></div>
            <StatusBadge status={a.status} label={a.status_label} /><i className="bi bi-chevron-right text-muted" />
          </Link>
        )) : <Empty icon="send" title="No applications here" text="Applications you submit will be tracked here." action={<Link className="btn btn-accent" to="/internships">Find internships</Link>} />}
      </div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function ApplicationDetail() {
  const { id } = useParams();
  const toast = useToast();
  const { data: a, error, reload } = useApi<any>(`/applications/${id}/`);
  useDocumentTitle(a ? `Application: ${a.internship.title}` : "Application");
  if (error) return <ErrorState error={error} />;
  if (!a) return <Loading />;
  return (
    <>
      <Link className="small" to="/applications"><i className="bi bi-arrow-left" /> All applications</Link>
      <div className="card mt-3 mb-4"><div className="card-body p-4">
        <div className="d-flex gap-3 align-items-center flex-wrap">
          <LogoBox src={a.internship.company_logo} name={a.internship.company_name} size="lg" />
          <div className="flex-grow-1"><h1 className="h4 mb-1"><Link className="text-reset" to={internshipPath(a.internship)}>{a.internship.title}</Link></h1><div className="text-muted">{a.internship.company_name} · {a.internship.location} · {a.internship.stipend}</div></div>
          <StatusBadge status={a.status} label={a.status_label} className="fs-6" />
        </div>
        {a.status === "rejected" ? (
          <div className="alert alert-info mt-4 mb-0">This one didn't work out, but keep going. <Link to={`/internships?category=${a.internship.category_slug}`}>See similar internships</Link>.</div>
        ) : a.status === "withdrawn" ? (
          <div className="alert alert-info mt-4 mb-0">You withdrew this application.</div>
        ) : (
          <div className="pipeline mt-4" aria-label="Application progress">
            {a.pipeline.map((p: any, k: number) => (
              <div key={p.value} className={`step ${k < a.pipeline_index ? "done" : k === a.pipeline_index ? "current" : ""}`}>
                <div className="dot">{k < a.pipeline_index ? <i className="bi bi-check" /> : k + 1}</div><span className="lbl">{p.label}</span>
              </div>
            ))}
          </div>
        )}
      </div></div>
      <div className="row g-4">
        <div className="col-lg-7">
          {!!a.interviews.length && (
            <div className="card mb-4"><div className="card-header">Interviews</div>
              {a.interviews.map((iv: Interview) => { const dm = dayMonth(iv.scheduled_at); return (
                <div className="list-row" key={iv.id}><div className="date-block"><div className="d">{dm.d}</div><div className="m">{dm.m}</div></div>
                  <div className="flex-grow-1"><div className="fw-semibold">{iv.round_name}</div><div className="small text-muted">{fmtDateTime(iv.scheduled_at)} · {iv.mode_label} · {iv.status_label}</div></div>
                  <Link className="btn btn-outline-primary btn-sm" to="/interviews">Manage</Link></div>
              ); })}
            </div>
          )}
          <div className="card"><div className="card-header">Your application</div><div className="card-body">
            <dl className="row mb-0 small">
              <dt className="col-sm-4">Resume</dt><dd className="col-sm-8"><button className="btn btn-link btn-sm p-0" onClick={() => downloadFile(`/resumes/${a.resume}/download/`, "resume").catch((e) => toast(e.message, "danger"))}>{a.resume_title}</button></dd>
              {a.branch_name && <><dt className="col-sm-4">Office</dt><dd className="col-sm-8">{a.branch_name}</dd></>}
              <dt className="col-sm-4">Availability</dt><dd className="col-sm-8">{a.availability || "-"}</dd>
              {a.answers?.map((x: any, k: number) => <Fragment key={k}><dt className="col-sm-4">{x.question}</dt><dd className="col-sm-8 text-pre-line">{x.answer}</dd></Fragment>)}
              <dt className="col-sm-4">Cover letter</dt><dd className="col-sm-8 text-pre-line">{a.cover_letter || "-"}</dd>
            </dl>
            {a.is_active && (
              <button className="btn btn-outline-danger btn-sm mt-3" onClick={async () => {
                if (!window.confirm("Withdraw this application? This can't be undone.")) return;
                try { await api(`/applications/${id}/withdraw/`, { method: "POST" }); toast("Application withdrawn."); reload(); }
                catch (e: any) { toast(e.message, "danger"); }
              }}>Withdraw application</button>
            )}
          </div></div>
        </div>
        <div className="col-lg-5">
          <div className="card"><div className="card-header">Activity</div><div className="card-body">
            <ul className="timeline">
              {a.history.map((h: any, k: number) => <li key={k}><div className="fw-semibold small">{h.to_label}</div><div className="small text-muted">{fmtDateTime(h.created_at)}</div>{h.note && <div className="small mt-1">“{h.note}”</div>}</li>)}
            </ul>
          </div></div>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ interviews

function RespondForm({ iv, onDone }: { iv: Interview; onDone: () => void }) {
  const toast = useToast();
  const [response, setResponse] = useState("accept");
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  return (
    <details className="mt-2" open={iv.student_response === "pending" && iv.status === "scheduled"}>
      <summary className="small fw-semibold">Respond</summary>
      <form className="mt-2 mw-480" onSubmit={async (e) => {
        e.preventDefault();
        try { await api(`/interviews/${iv.id}/respond/`, { body: { response, note } }); toast("Response sent to the company."); onDone(); }
        catch (e2: any) { setErr((e2 as ApiError).fields.note || e2.message); }
      }}>
        <div className="d-flex flex-wrap gap-3 mb-2">
          {[["accept", "Confirm"], ["reschedule", "Request another time"], ["decline", "Decline"]].map(([v, l]) => (
            <label className="form-check" key={v}><input className="form-check-input" type="radio" name={`resp-${iv.id}`} checked={response === v} onChange={() => setResponse(v)} /> {l}</label>
          ))}
        </div>
        <TextArea label="Note" hideLabel value={note} onChange={setNote} rows={2} maxLength={500} placeholder="Optional note (required when requesting another time)" error={err} className="mb-2" />
        <button className="btn btn-primary btn-sm">Send response</button>
      </form>
    </details>
  );
}

export function StudentInterviews() {
  useDocumentTitle("Interviews");
  const toast = useToast();
  const up = useApi<Interview[]>("/interviews/", { scope: "upcoming" });
  const past = useApi<Interview[]>("/interviews/", { scope: "past" });
  const { reloadUser } = useAuth();
  return (
    <>
      <h1 className="h3 mb-4">Interviews</h1>
      <h2 className="h6 text-muted text-uppercase mb-2">Upcoming</h2>
      <div className="card mb-4">
        {!up.data ? <Loading /> : up.data.length ? up.data.map((iv) => { const dm = dayMonth(iv.scheduled_at); return (
          <div className="list-row align-items-start flex-wrap" key={iv.id}>
            <div className="date-block"><div className="d">{dm.d}</div><div className="m">{dm.m}</div></div>
            <div className="flex-grow-1 min-w-0">
              <div className="fw-semibold">{iv.round_name}: {iv.internship_title}</div>
              <div className="small text-muted">{iv.company_name} · {fmtDateTime(iv.scheduled_at)} · {iv.duration_minutes} min</div>
              <div className="small mt-1"><i className={`bi bi-${iv.mode === "video" ? "camera-video" : iv.mode === "phone" ? "telephone" : "building"} me-1`} />{iv.mode_label}
                {iv.meeting_link && <> · <a href={iv.meeting_link} target="_blank" rel="noopener noreferrer">Join link</a></>}{iv.location && ` · ${iv.location}`}</div>
              {iv.instructions && <div className="small text-muted mt-1 text-pre-line">{iv.instructions}</div>}
              <div className="mt-2 d-flex flex-wrap gap-2 align-items-center">
                {iv.status === "reschedule" ? <span className="chip chip-orange">Reschedule requested</span> : iv.student_response === "accepted" ? <span className="chip chip-green"><i className="bi bi-check2" />Confirmed</span> : <span className="chip chip-orange">Awaiting your response</span>}
                <button className="btn btn-ghost btn-sm" onClick={() => downloadFile(`/interviews/${iv.id}/calendar.ics`, "interview.ics").catch((e) => toast(e.message, "danger"))}><i className="bi bi-calendar-plus me-1" />Add to calendar</button>
              </div>
              <RespondForm iv={iv} onDone={() => { up.reload(); past.reload(); reloadUser(); }} />
            </div>
          </div>
        ); }) : <Empty icon="calendar-event" title="No upcoming interviews" text="When a company invites you, it'll appear here." />}
      </div>
      {!!past.data?.length && (
        <>
          <h2 className="h6 text-muted text-uppercase mb-2">Past &amp; cancelled</h2>
          <div className="card">
            {past.data.map((iv) => (
              <div className="list-row" key={iv.id}><div className="flex-grow-1"><div className="fw-semibold small">{iv.internship_title} · {iv.round_name}</div><div className="small text-muted">{fmtDateTime(iv.scheduled_at)}</div></div><span className="chip">{iv.status_label}</span></div>
            ))}
          </div>
        </>
      )}
    </>
  );
}
