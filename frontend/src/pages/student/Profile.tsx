import PlaceField from "../../components/PlaceField";
import { useEffect, useRef, useState, type ReactElement } from "react";
import { CheckField, FormError, SelectField, SubmitButton, TextArea, TextField } from "../../components/fields";
import { useToast } from "../../components/toast";
import { Avatar, ErrorState, Loading } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fmtDate } from "../../lib/format";
import { useApi, useDocumentTitle, useForm } from "../../lib/hooks";
import { educationMeta, educationTitle, isSchool } from "../../lib/education";
import { useMeta } from "../../lib/meta";

type Values = Record<string, any>;
type FieldDef = {
  name: string; label: string | ((v: Values) => string); type?: "text" | "date" | "number" | "url" | "textarea" | "check" | "select";
  required?: boolean | ((v: Values) => boolean); col?: string; options?: string;
  show?: (v: Values) => boolean; help?: string;
};
const labelOf = (fd: FieldDef, v: Values) => (typeof fd.label === "function" ? fd.label(v) : fd.label);
const requiredOf = (fd: FieldDef, v: Values) => (typeof fd.required === "function" ? fd.required(v) : !!fd.required);
const shown = (fd: FieldDef, v: Values) => !fd.show || fd.show(v);
const school = (v: Values) => isSchool(v.level);

const SECTIONS: { key: string; label: string; endpoint: string; fields: FieldDef[]; render: (x: any) => ReactElement }[] = [
  {
    key: "education", label: "Education", endpoint: "/student/educations/",
    fields: [
      { name: "level", label: "Level", type: "select", options: "education_level", required: true, col: "col-md-4" },
      { name: "institution", label: (v) => (school(v) ? "School" : "Institution"), required: true, col: "col-md-8" },
      { name: "degree", label: (v) => (school(v) ? "Degree / stream (optional)" : "Degree"), required: (v) => !school(v), col: "col-md-6" },
      { name: "field_of_study", label: "Field of study", col: "col-md-6", show: (v) => !school(v) },
      { name: "start_year", label: "Start year", type: "number", required: true, col: "col-md-4", show: (v) => !school(v) },
      { name: "end_year", label: (v) => (school(v) ? "Year of passing" : "End year (expected)"), type: "number", required: school, col: "col-md-4" },
      { name: "grade", label: "Result", col: "col-md-4", help: "e.g. 85%, 8.6 CGPA or A1" },
      { name: "is_current", label: "I'm currently studying here", type: "check", col: "col-12", show: (v) => !school(v) },
    ],
    render: (e) => (<><div className="fw-semibold">{educationTitle(e)}</div><div className="small text-muted">{educationMeta(e)}</div></>),
  },
  {
    key: "experience", label: "Experience", endpoint: "/student/experiences/",
    fields: [
      { name: "role", label: "Role", required: true, col: "col-md-6" },
      { name: "organisation", label: "Organisation", required: true, col: "col-md-6" },
      { name: "start_date", label: "Start date", type: "date", required: true, col: "col-md-6" },
      { name: "end_date", label: "End date", type: "date", col: "col-md-6" },
      { name: "description", label: "What did you do?", type: "textarea", col: "col-12" },
      { name: "is_current", label: "I currently work here", type: "check", col: "col-12" },
    ],
    render: (x) => (<><div className="fw-semibold">{x.role} · {x.organisation}</div><div className="small text-muted">{fmtDate(x.start_date, { month: "short", year: "numeric" })} – {x.is_current ? "Present" : x.end_date ? fmtDate(x.end_date, { month: "short", year: "numeric" }) : ""}</div>{x.description && <div className="small mt-1 text-pre-line">{x.description}</div>}</>),
  },
  {
    key: "project", label: "Projects", endpoint: "/student/projects/",
    fields: [
      { name: "title", label: "Title", required: true, col: "col-md-6" },
      { name: "url", label: "Link", type: "url", col: "col-md-6" },
      { name: "description", label: "Description", type: "textarea", required: true, col: "col-12" },
      { name: "start_date", label: "Start date", type: "date", col: "col-md-6" },
      { name: "end_date", label: "End date", type: "date", col: "col-md-6" },
    ],
    render: (p) => (<><div className="fw-semibold">{p.title}{p.url && <> <a href={p.url} target="_blank" rel="noopener noreferrer nofollow" className="small"><i className="bi bi-box-arrow-up-right" /><span className="visually-hidden">Open link</span></a></>}</div><div className="small mt-1">{p.description.slice(0, 240)}</div></>),
  },
  {
    key: "certification", label: "Certifications", endpoint: "/student/certifications/",
    fields: [
      { name: "name", label: "Name", required: true, col: "col-md-6" },
      { name: "issuer", label: "Issuer", required: true, col: "col-md-6" },
      { name: "issued_on", label: "Issued on", type: "date", col: "col-md-6" },
      { name: "credential_url", label: "Credential URL", type: "url", col: "col-md-6" },
    ],
    render: (c) => (<><div className="fw-semibold">{c.name}</div><div className="small text-muted">{c.issuer}{c.issued_on && ` · ${fmtDate(c.issued_on, { month: "short", year: "numeric" })}`}{c.credential_url && <> · <a href={c.credential_url} target="_blank" rel="noopener noreferrer nofollow">View credential</a></>}</div></>),
  },
];

function SectionCard({ s }: { s: (typeof SECTIONS)[number] }) {
  const { data, reload } = useApi<any[]>(s.endpoint);
  const { meta } = useMeta();
  const toast = useToast();
  const [editing, setEditing] = useState<any | null>(null); // {} = new
  const f = useForm<Record<string, any>>({});
  const open = (item: any) => {
    setEditing(item);
    const init: Record<string, any> = {};
    s.fields.forEach((fd) => (init[fd.name] = item[fd.name] ?? (fd.type === "check" ? false : "")));
    f.setValues(init);
    f.setErrors({});
    f.setFormError("");
  };
  const save = async () => {
    const body: Record<string, any> = {};
    for (const fd of s.fields) {
      if (!shown(fd, f.values)) continue;  // hidden fields (e.g. start year for 10th) aren't sent
      const v = f.values[fd.name];
      body[fd.name] = v === "" ? (fd.type === "date" || fd.type === "number" ? null : "") : fd.type === "number" ? Number(v) : v;
    }
    await f.submit(() => (editing.id ? api(`${s.endpoint}${editing.id}/`, { method: "PATCH", body }) : api(s.endpoint, { body })));
    toast(`${s.label} saved.`);
    setEditing(null);
    reload();
  };
  return (
    <div className="card mb-4">
      <div className="card-header d-flex justify-content-between align-items-center">
        {s.label}
        {!editing && <button className="btn btn-outline-primary btn-sm" onClick={() => open({})}><i className="bi bi-plus-lg" /> Add</button>}
      </div>
      {editing && (
        <form className="card-body border-bottom bg-light" noValidate onSubmit={async (e) => { e.preventDefault(); try { await save(); } catch { /* inline */ } }}>
          <FormError text={f.formError} />
          <div className="row gx-3">
            {s.fields.filter((fd) => shown(fd, f.values)).map((fd) => {
              const label = labelOf(fd, f.values);
              const required = requiredOf(fd, f.values);
              return (
                <div className={fd.col || "col-12"} key={fd.name}>
                  {fd.type === "textarea" ? (
                    <TextArea label={label} value={f.values[fd.name]} onChange={(v) => f.set(fd.name, v)} error={f.errors[fd.name]} required={required} rows={3} />
                  ) : fd.type === "check" ? (
                    <CheckField label={label} checked={!!f.values[fd.name]} onChange={(v) => f.set(fd.name, v)} />
                  ) : fd.type === "select" ? (
                    <SelectField label={label} value={f.values[fd.name]} onChange={(v) => f.set(fd.name, v)} options={meta?.choices[fd.options!] || []} empty="Choose…" error={f.errors[fd.name]} required={required} />
                  ) : (
                    <TextField label={label} type={fd.type || "text"} value={f.values[fd.name]} onChange={(v) => f.set(fd.name, v)} error={f.errors[fd.name]} required={required} help={fd.help} />
                  )}
                </div>
              );
            })}
          </div>
          <div className="d-flex gap-2"><SubmitButton busy={f.busy} className="btn btn-primary btn-sm">Save</SubmitButton><button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>Cancel</button></div>
        </form>
      )}
      {data?.map((item) => (
        <div className="list-row align-items-start" key={item.id}>
          <div className="flex-grow-1">{s.render(item)}</div>
          <button className="btn btn-ghost btn-sm" onClick={() => open(item)} aria-label="Edit"><i className="bi bi-pencil" /></button>
          <button className="btn btn-ghost btn-sm text-danger" aria-label="Delete" onClick={async () => {
            if (!window.confirm("Remove this entry?")) return;
            await api(`${s.endpoint}${item.id}/`, { method: "DELETE" });
            reload();
          }}><i className="bi bi-trash" /></button>
        </div>
      ))}
      {data && !data.length && !editing && <div className="card-body text-muted small">No {s.label.toLowerCase()} added yet.</div>}
    </div>
  );
}

export default function StudentProfile() {
  useDocumentTitle("My profile");
  const { meta } = useMeta();
  const { reloadUser } = useAuth();
  const toast = useToast();
  const { data, setData, error, loading, reload } = useApi<any>("/student/profile/");
  const f = useForm<Record<string, any>>({});
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (data) f.setValues({ ...data, skills: (data.skills || []).join(", "), city: data.city ?? "", date_of_birth: data.date_of_birth ?? "", gender: data.gender ?? "" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);
  if (loading && !data) return <Loading />;
  if (error || !data) return <ErrorState error={error} retry={reload} />;
  const v = f.values;

  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-4 flex-wrap gap-2">
        <h1 className="h3 mb-0">My profile</h1>
        <span className="chip chip-orange">{data.completion}% complete</span>
      </div>
      <form className="card mb-4" noValidate onSubmit={async (e) => {
        e.preventDefault();
        try {
          const body = {
            full_name: v.full_name, headline: v.headline, bio: v.bio, date_of_birth: v.date_of_birth || null, gender: v.gender,
            city: v.city ? Number(v.city) : null, linkedin_url: v.linkedin_url, portfolio_url: v.portfolio_url,
            skills: String(v.skills || "").split(",").map((s: string) => s.trim()).filter(Boolean),
          };
          setData(await f.submit(() => api("/student/profile/", { method: "PATCH", body })));
          toast("Profile updated.");
          reloadUser();
        } catch { /* inline */ }
      }}>
        <div className="card-header">Personal details</div>
        <div className="card-body">
          <FormError text={f.formError} />
          <div className="d-flex gap-3 align-items-center mb-3">
            <Avatar src={data.photo} name={data.full_name || "?"} size="lg" />
            <div className="d-flex gap-2 flex-wrap">
              <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="d-none" aria-label="Upload photo" onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const fd = new FormData();
                fd.append("photo", file);
                try { setData(await api("/student/profile/photo/", { body: fd })); toast("Photo updated."); reloadUser(); }
                catch (err: any) { toast(err.fields?.photo || err.message, "danger"); }
                e.target.value = "";
              }} />
              <button type="button" className="btn btn-outline-primary btn-sm" onClick={() => fileRef.current?.click()}><i className="bi bi-upload me-1" />Upload photo</button>
              {data.photo && <button type="button" className="btn btn-ghost btn-sm" onClick={async () => { setData(await api("/student/profile/photo/", { method: "DELETE" })); reloadUser(); }}>Remove</button>}
              <div className="form-text w-100">JPG, PNG or WebP, up to 2 MB.</div>
            </div>
          </div>
          <div className="row gx-3">
            <div className="col-md-6"><TextField label="Full name" value={v.full_name} onChange={(x) => f.set("full_name", x)} error={f.errors.full_name} required /></div>
            <div className="col-md-6"><PlaceField label="Current city, town or village" value={v.city} onChange={(x) => f.set("city", x)} error={f.errors.city} /></div>
            <div className="col-12"><TextField label="Headline" value={v.headline} onChange={(x) => f.set("headline", x)} maxLength={140} placeholder="e.g. Final-year B.Com student interested in finance" error={f.errors.headline} /></div>
            <div className="col-12"><TextArea label="About you" value={v.bio} onChange={(x) => f.set("bio", x)} maxLength={1500} error={f.errors.bio} /></div>
            <div className="col-md-6"><TextField label="Date of birth" type="date" value={v.date_of_birth} onChange={(x) => f.set("date_of_birth", x)} error={f.errors.date_of_birth} /></div>
            <div className="col-md-6"><SelectField label="Gender" value={v.gender} onChange={(x) => f.set("gender", x)} empty="Choose…" options={meta?.choices.gender || []} /></div>
            <div className="col-md-6"><TextField label="LinkedIn URL" type="url" value={v.linkedin_url} onChange={(x) => f.set("linkedin_url", x)} error={f.errors.linkedin_url} /></div>
            <div className="col-md-6"><TextField label="Portfolio URL" type="url" value={v.portfolio_url} onChange={(x) => f.set("portfolio_url", x)} error={f.errors.portfolio_url} /></div>
            <div className="col-12"><SkillsInput value={v.skills} onChange={(x) => f.set("skills", x)} error={f.errors.skills} /></div>
          </div>
          <SubmitButton busy={f.busy} className="btn btn-primary">Save details</SubmitButton>
        </div>
      </form>
      {SECTIONS.map((s) => <SectionCard key={s.key} s={s} />)}
    </>
  );
}

/** Comma-separated skills with live suggestions from /skills/suggest/. */
export function SkillsInput({ value, onChange, error, label = "Skills" }: { value: string; onChange: (v: string) => void; error?: string; label?: string }) {
  const [opts, setOpts] = useState<string[]>([]);
  const t = useRef<number | undefined>(undefined);
  const listId = "skill-options";
  return (
    <>
      <TextField label={label} value={value} list={listId} placeholder="e.g. Excel, Tally, Communication" help="Separate skills with commas." error={error}
        onChange={(v) => {
          onChange(v);
          const parts = v.split(",");
          const last = parts[parts.length - 1].trim();
          window.clearTimeout(t.current);
          if (last.length < 2) return;
          t.current = window.setTimeout(async () => {
            const r = await api<{ results: string[] }>("/skills/suggest/", { params: { q: last }, auth: false });
            const prefix = parts.slice(0, -1).map((p) => p.trim()).filter(Boolean);
            setOpts(r.results.map((n) => [...prefix, n].join(", ")));
          }, 200);
        }} />
      <datalist id={listId}>{opts.map((o) => <option key={o} value={o} />)}</datalist>
    </>
  );
}
