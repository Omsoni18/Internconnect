import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { CheckField, FormError, SubmitButton, TextArea, TextField } from "../../components/fields";
import { internshipPath } from "../../components/InternshipCard";
import { useToast } from "../../components/toast";
import { Empty, ErrorState, Loading, Pagination, PillTabs, StatCard, StatusBadge } from "../../components/ui";
import { api, downloadFile } from "../../lib/api";
import { fmtDate, fmtDateTime, timeAgo } from "../../lib/format";
import { useApi, useDocumentTitle, useForm, useQueryState } from "../../lib/hooks";
import { useMeta } from "../../lib/meta";
import type { Paginated } from "../../lib/types";

function useAction(reload: () => void) {
  const toast = useToast();
  return async (fn: () => Promise<any>, ok: string, confirm?: string) => {
    if (confirm && !window.confirm(confirm)) return;
    try { await fn(); toast(ok); reload(); } catch (e: any) { toast(e.message, "danger"); }
  };
}

function SearchBar({ value, onSearch, placeholder }: { value: string; onSearch: (q: string) => void; placeholder: string }) {
  const [q, setQ] = useState(value);
  return (
    <form className="d-flex gap-2 mb-3 flex-wrap" onSubmit={(e) => { e.preventDefault(); onSearch(q); }}>
      <label className="visually-hidden" htmlFor="adm-q">Search</label>
      <input id="adm-q" className="form-control mw-480" value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} />
      <button className="btn btn-primary">Search</button>
    </form>
  );
}

export function AdminOverview() {
  useDocumentTitle("Admin overview");
  const { data: s, error, reload } = useApi<any>("/admin/stats/");
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!s) return <Loading />;
  const peak = Math.max(1, ...s.signups.map((d: any) => d.count));
  return (
    <>
      <h1 className="h3 mb-4">Platform overview</h1>
      <div className="row g-3 mb-4">
        <div className="col-6 col-xl-3"><StatCard to="/staff/users?role=student" icon="mortarboard" num={s.students.toLocaleString("en-IN")} label="Students" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/staff/companies" icon="building" num={s.companies} label={`Companies · ${s.verified_companies} verified`} /></div>
        <div className="col-6 col-xl-3"><StatCard to="/staff/listings?moderation=approved" icon="broadcast" tone="green" num={s.live_internships} label="Live internships" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/staff/applications" icon="send" num={s.applications} label={`Applications · ${s.applications_week} this week`} /></div>
      </div>
      <div className="row g-3 mb-4">
        <div className="col-md-4"><StatCard to="/staff/verifications" icon="patch-question" tone="orange" num={s.pending_verifications} label="Pending verifications" /></div>
        <div className="col-md-4"><StatCard to="/staff/listings?moderation=flagged" icon="flag" tone="orange" num={s.flagged_internships} label="Flagged listings" /></div>
        <div className="col-md-4"><StatCard to="/staff/reports" icon="exclamation-octagon" tone="orange" num={s.open_reports} label="Open complaints" /></div>
      </div>
      <div className="row g-4">
        <div className="col-xl-7">
          <div className="card mb-4"><div className="card-header d-flex justify-content-between">New sign-ups <span className="small text-muted fw-normal">last 14 days · {s.new_users_week} this week</span></div><div className="card-body">
            <div className="bars" role="img" aria-label="Daily sign-ups for the last 14 days">
              {s.signups.map((d: any) => <div className="bar" key={d.day} title={`${fmtDate(d.day)}: ${d.count}`}><span style={{ height: `${Math.max(2, (100 * d.count) / peak)}%` }} /></div>)}
            </div>
            <div className="bars-labels mt-1">{s.signups.map((d: any) => <span key={d.day}>{d.day.slice(8)}</span>)}</div>
          </div></div>
          <div className="card"><div className="card-header d-flex justify-content-between">Recent activity <Link className="small fw-normal" to="/staff/audit-logs">Audit log</Link></div>
            <div className="table-responsive"><table className="table table-sm align-middle small"><tbody>
              {s.recent_logs.map((l: any) => <tr key={l.id}><td className="text-nowrap text-muted">{fmtDateTime(l.created_at)}</td><td><code>{l.action}</code></td><td>{(l.target || "").slice(0, 40)}</td><td className="text-muted">{l.actor || "system"}</td></tr>)}
              {!s.recent_logs.length && <tr><td className="text-muted">No activity yet.</td></tr>}
            </tbody></table></div>
          </div>
        </div>
        <div className="col-xl-5">
          <div className="card mb-4"><div className="card-header">Applications by status</div><div className="card-body">
            {s.applications_by_status.map((r: any) => <div className="d-flex justify-content-between small py-1 border-bottom" key={r.status}><span>{r.label}</span><strong>{r.count}</strong></div>)}
          </div></div>
          <div className="card"><div className="card-header">Top fields by listings</div><div className="card-body">
            {s.top_categories.map((c: any) => <div className="d-flex justify-content-between small py-1 border-bottom" key={c.name}><span>{c.name}</span><strong>{c.n}</strong></div>)}
          </div></div>
        </div>
      </div>
    </>
  );
}

export function AdminUsers() {
  useDocumentTitle("Users");
  const { meta } = useMeta();
  const [query, update] = useQueryState();
  const { data, reload } = useApi<Paginated<any>>("/admin/users/", query);
  const act = useAction(reload);
  return (
    <>
      <h1 className="h3 mb-3">Users</h1>
      <SearchBar value={query.q || ""} onSearch={(q) => update({ q })} placeholder="Email, name or phone" />
      <PillTabs items={[{ value: "", label: "All roles" }, ...(meta?.choices.roles || [])]} value={query.role || ""} onChange={(v) => update({ role: v })} />
      <div className="card"><div className="table-responsive"><table className="table table-hover align-middle">
        <thead><tr><th>User</th><th>Role</th><th>Joined</th><th>Last login</th><th>Status</th><th /></tr></thead>
        <tbody>
          {data?.results.map((u) => (
            <tr key={u.id}>
              <td><div className="fw-semibold">{u.full_name}</div><div className="small text-muted">{u.email} {u.phone}</div></td>
              <td>{u.role_label || "(not chosen)"}{u.is_staff && <span className="chip chip-blue ms-1">staff</span>}</td>
              <td className="small">{fmtDate(u.date_joined)}</td>
              <td className="small">{u.last_login ? fmtDate(u.last_login) : "-"}</td>
              <td>{u.is_active ? <span className="badge text-bg-success">Active</span> : <span className="badge text-bg-secondary">Deactivated</span>}</td>
              <td className="text-end">{!u.is_superuser && <button className={`btn btn-sm ${u.is_active ? "btn-outline-danger" : "btn-outline-primary"}`} onClick={() => act(() => api(`/admin/users/${u.id}/toggle/`, { method: "POST" }), u.is_active ? "User deactivated." : "User reactivated.", `${u.is_active ? "Deactivate" : "Reactivate"} ${u.email || u.phone}?`)}>{u.is_active ? "Deactivate" : "Reactivate"}</button>}</td>
            </tr>
          ))}
          {data && !data.results.length && <tr><td colSpan={6} className="text-muted">No users found.</td></tr>}
        </tbody>
      </table></div>{!data && <Loading />}</div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function AdminVerifications() {
  useDocumentTitle("Verifications");
  const [query, update] = useQueryState();
  const status = query.status || "pending";
  const { data } = useApi<Paginated<any>>("/admin/verifications/", { status, page: query.page });
  return (
    <>
      <h1 className="h3 mb-3">Company verifications</h1>
      <PillTabs items={[{ value: "pending", label: "Pending" }, { value: "approved", label: "Approved" }, { value: "rejected", label: "Rejected" }, { value: "all", label: "All" }]} value={status} onChange={(v) => update({ status: v })} />
      <div className="card">
        {!data ? <Loading /> : data.results.length ? data.results.map((v) => (
          <Link className="list-row text-decoration-none text-reset" key={v.id} to={`/staff/verifications/${v.id}`}>
            <div className="flex-grow-1"><div className="fw-semibold">{v.company.name}</div><div className="small text-muted">{v.legal_name} · {v.document_type_label} · submitted {timeAgo(v.created_at)}</div></div>
            <span className={`badge text-bg-${v.status === "approved" ? "success" : v.status === "rejected" ? "danger" : "info"}`}>{v.status_label}</span><i className="bi bi-chevron-right text-muted" />
          </Link>
        )) : <Empty icon="patch-check" title="Nothing to review" />}
      </div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function AdminVerificationDetail() {
  const { id } = useParams();
  const toast = useToast();
  const { data: v, reload, error } = useApi<any>(`/admin/verifications/${id}/`);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  useDocumentTitle("Verify company");
  if (error) return <ErrorState error={error} />;
  if (!v) return <Loading />;
  const decide = async (decision: string) => {
    setBusy(true);
    try { await api(`/admin/verifications/${id}/`, { body: { decision, notes } }); toast(`Verification ${decision}d.`); reload(); }
    catch (e: any) { toast(e.message, "danger"); } finally { setBusy(false); }
  };
  return (
    <>
      <Link className="small" to="/staff/verifications"><i className="bi bi-arrow-left" /> Verifications</Link>
      <div className="row g-4 mt-1">
        <div className="col-lg-7"><div className="card">
          <div className="card-header d-flex justify-content-between">{v.company.name} <span className={`badge text-bg-${v.status === "approved" ? "success" : v.status === "rejected" ? "danger" : "info"}`}>{v.status_label}</span></div>
          <div className="card-body"><dl className="row small mb-0">
            <dt className="col-sm-4">Legal name</dt><dd className="col-sm-8">{v.legal_name}</dd>
            <dt className="col-sm-4">GSTIN</dt><dd className="col-sm-8">{v.gstin || "-"}</dd>
            <dt className="col-sm-4">CIN</dt><dd className="col-sm-8">{v.cin || "-"}</dd>
            <dt className="col-sm-4">Official email</dt><dd className="col-sm-8">{v.official_email}</dd>
            <dt className="col-sm-4">Account</dt><dd className="col-sm-8">{v.account_email}</dd>
            <dt className="col-sm-4">Website</dt><dd className="col-sm-8">{v.website ? <a href={v.website} target="_blank" rel="noopener noreferrer">{v.website}</a> : "-"}</dd>
            <dt className="col-sm-4">City</dt><dd className="col-sm-8">{v.city || "-"}</dd>
            <dt className="col-sm-4">Document</dt><dd className="col-sm-8">{v.document_type_label}: <button className="btn btn-link btn-sm p-0" onClick={() => downloadFile(`/admin/verifications/${id}/document/`, "document").catch((e) => toast(e.message, "danger"))}><i className="bi bi-download" /> Download</button></dd>
            {v.reviewed_by && <><dt className="col-sm-4">Reviewed</dt><dd className="col-sm-8">{v.reviewed_by} · {fmtDateTime(v.reviewed_at)}<br />{v.reviewer_notes}</dd></>}
          </dl></div>
        </div></div>
        <div className="col-lg-5">
          {v.status === "pending" && (
            <div className="card"><div className="card-header">Decision</div><div className="card-body">
              <p className="small text-muted">Check the GSTIN on the GST portal / CIN on the MCA portal, confirm the document matches the legal name, and that the official email domain matches the website.</p>
              <TextArea label="Notes (shared with the company when rejecting)" value={notes} onChange={setNotes} rows={3} />
              <div className="d-flex gap-2">
                <button className="btn btn-primary" disabled={busy} onClick={() => decide("approve")}><i className="bi bi-check-lg me-1" />Approve</button>
                <button className="btn btn-outline-danger" disabled={busy || !notes.trim()} onClick={() => decide("reject")}>Reject</button>
              </div>
            </div></div>
          )}
        </div>
      </div>
    </>
  );
}

export function AdminCompanies() {
  useDocumentTitle("Companies");
  const [query, update] = useQueryState();
  const { data, reload } = useApi<Paginated<any>>("/admin/companies/", query);
  const act = useAction(reload);
  return (
    <>
      <h1 className="h3 mb-3">Companies</h1>
      <SearchBar value={query.q || ""} onSearch={(q) => update({ q })} placeholder="Company name or email" />
      <PillTabs items={[{ value: "", label: "All" }, { value: "reported", label: "Reported" }, { value: "unverified", label: "Unverified" }, { value: "suspended", label: "Suspended" }]} value={query.filter || ""} onChange={(v) => update({ filter: v })} />
      <div className="card"><div className="table-responsive"><table className="table table-hover align-middle">
        <thead><tr><th>Company</th><th>Status</th><th>Listings</th><th>Open reports</th><th /></tr></thead>
        <tbody>
          {data?.results.map((c) => (
            <tr key={c.id}>
              <td><Link className="fw-semibold" to={`/companies/${c.slug}`}>{c.name}</Link><div className="small text-muted">{c.account}{c.city && ` · ${c.city}`}</div></td>
              <td>{c.is_suspended ? <span className="badge text-bg-danger">Suspended</span> : c.is_verified ? <span className="badge text-bg-success">Verified</span> : <span className="badge text-bg-light">Unverified</span>}</td>
              <td>{c.n_listings}</td>
              <td>{c.n_reports ? <Link className="chip chip-red text-decoration-none" to="/staff/reports?target=company">{c.n_reports}</Link> : 0}</td>
              <td className="text-end"><button className={`btn btn-sm ${c.is_suspended ? "btn-outline-primary" : "btn-outline-danger"}`} onClick={() => act(() => api(`/admin/companies/${c.id}/suspend/`, { method: "POST" }), c.is_suspended ? "Company reinstated." : "Company suspended.", c.is_suspended ? `Reinstate ${c.name}?` : `Suspend ${c.name}? All its live listings will be closed.`)}>{c.is_suspended ? "Reinstate" : "Suspend"}</button></td>
            </tr>
          ))}
          {data && !data.results.length && <tr><td colSpan={5} className="text-muted">No companies found.</td></tr>}
        </tbody>
      </table></div>{!data && <Loading />}</div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function AdminListings() {
  useDocumentTitle("Listing moderation");
  const [query, update] = useQueryState();
  const moderation = query.moderation || "flagged";
  const { data, reload } = useApi<Paginated<any>>("/admin/listings/", { ...query, moderation });
  const act = useAction(reload);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const moderate = (id: string, action: string) => act(() => api(`/admin/listings/${id}/moderate/`, { body: { action, notes: notes[id] || "" } }), `Listing ${action === "flag" ? "flagged" : `${action}d`}.`, action === "remove" ? "Remove this listing? The company will be notified." : undefined);
  return (
    <>
      <h1 className="h3 mb-3">Listing moderation</h1>
      <SearchBar value={query.q || ""} onSearch={(q) => update({ q })} placeholder="Title or company" />
      <PillTabs items={[{ value: "flagged", label: "Flagged" }, { value: "approved", label: "Approved" }, { value: "removed", label: "Removed" }, { value: "all", label: "All" }]} value={moderation} onChange={(v) => update({ moderation: v })} />
      <div className="card">
        {!data ? <Loading /> : data.results.length ? data.results.map((i) => (
          <div className="list-row flex-wrap align-items-start" key={i.id}>
            <div className="flex-grow-1 min-w-0">
              <Link className="fw-semibold" to={`/internships/${i.id}/x`}>{i.title}</Link> {i.n_reports > 0 && <span className="chip chip-red">{i.n_reports} report{i.n_reports > 1 ? "s" : ""}</span>}
              <div className="small text-muted">{i.company}{!i.company_verified && " (unverified)"} · {i.status_label} · {i.stipend} · {i.n_apps} applicants · posted {fmtDate(i.created_at, { day: "2-digit", month: "short" })}</div>
              {i.moderation_note && <div className="small mt-1"><i className="bi bi-info-circle me-1" />{i.moderation_note}</div>}
            </div>
            <div className="d-flex gap-2 flex-wrap align-items-center">
              <label className="visually-hidden" htmlFor={`n-${i.id}`}>Note</label>
              <input id={`n-${i.id}`} className="form-control form-control-sm" placeholder="Note (optional)" value={notes[i.id] || ""} onChange={(e) => setNotes({ ...notes, [i.id]: e.target.value })} />
              {i.moderation !== "approved" && <button className="btn btn-sm btn-outline-primary" onClick={() => moderate(i.id, "approve")}>Approve</button>}
              {i.moderation === "approved" && <button className="btn btn-sm btn-outline-primary" onClick={() => moderate(i.id, "flag")}>Flag</button>}
              {i.moderation !== "removed" && <button className="btn btn-sm btn-outline-danger" onClick={() => moderate(i.id, "remove")}>Remove</button>}
            </div>
          </div>
        )) : <Empty icon="flag" title="Nothing here" text="No listings match this filter." />}
      </div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function AdminApplications() {
  useDocumentTitle("Applications");
  const { meta } = useMeta();
  const [query, update] = useQueryState();
  const { data } = useApi<Paginated<any>>("/admin/applications/", query);
  return (
    <>
      <h1 className="h3 mb-3">All applications</h1>
      <SearchBar value={query.q || ""} onSearch={(q) => update({ q })} placeholder="Internship, company or student" />
      <PillTabs items={[{ value: "", label: "Any status" }, ...(meta?.choices.application_status || [])]} value={query.status || ""} onChange={(v) => update({ status: v })} />
      <div className="card"><div className="table-responsive"><table className="table table-hover align-middle small">
        <thead><tr><th>Student</th><th>Internship</th><th>Company</th><th>Status</th><th>Applied</th></tr></thead>
        <tbody>
          {data?.results.map((a) => <tr key={a.id}><td>{a.student}<div className="text-muted">{a.student_email}</div></td><td><Link to={internshipPath(a.internship)}>{a.internship.title}</Link></td><td>{a.company}</td><td><StatusBadge status={a.status} label={a.status_label} /></td><td className="text-nowrap">{fmtDate(a.created_at)}</td></tr>)}
          {data && !data.results.length && <tr><td colSpan={5} className="text-muted">No applications found.</td></tr>}
        </tbody>
      </table></div>{!data && <Loading />}</div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function AdminReports() {
  useDocumentTitle("Complaints");
  const [query, update] = useQueryState();
  const status = query.status || "open";
  const { data, reload } = useApi<Paginated<any>>("/admin/reports/", { ...query, status });
  const act = useAction(reload);
  const [notes, setNotes] = useState<Record<string, string>>({});
  return (
    <>
      <h1 className="h3 mb-3">Complaints &amp; reports</h1>
      <div className="d-flex flex-wrap gap-2">
        <PillTabs items={[{ value: "open", label: "Open" }, { value: "resolved", label: "Resolved" }, { value: "dismissed", label: "Dismissed" }]} value={status} onChange={(v) => update({ status: v })} />
        <div className="ms-auto mw-100"><PillTabs items={[{ value: "", label: "All targets" }, { value: "company", label: "Companies" }, { value: "internship", label: "Listings" }]} value={query.target || ""} onChange={(v) => update({ target: v })} /></div>
      </div>
      <div className="card">
        {!data ? <Loading /> : data.results.length ? data.results.map((r) => (
          <div className="list-row flex-wrap align-items-start" key={r.id}>
            <div className="flex-grow-1 min-w-0">
              <div className="fw-semibold"><span className="chip chip-red">{r.reason_label}</span>{" "}
                {r.company ? <>Company: <Link to={`/companies/${r.company.slug}`}>{r.company.name}</Link></> : <>Listing: <Link to={internshipPath(r.internship)}>{r.internship.title}</Link> <span className="text-muted small">({r.internship.company})</span></>}
              </div>
              <div className="small mt-1 text-pre-line">{r.description}</div>
              <div className="small text-muted mt-1">By {r.reporter} · {timeAgo(r.created_at)}{r.resolved_by && ` · ${r.status_label} by ${r.resolved_by}: ${r.resolution_notes}`}</div>
            </div>
            {r.status === "open" && (
              <div className="d-flex gap-2 flex-wrap align-items-center">
                <label className="visually-hidden" htmlFor={`rn-${r.id}`}>Notes</label>
                <input id={`rn-${r.id}`} className="form-control form-control-sm" placeholder="Resolution notes" value={notes[r.id] || ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
                <button className="btn btn-sm btn-primary" onClick={() => act(() => api(`/admin/reports/${r.id}/resolve/`, { body: { action: "resolve", notes: notes[r.id] || "" } }), "Report resolved.")}>Resolve</button>
                <button className="btn btn-sm btn-ghost" onClick={() => act(() => api(`/admin/reports/${r.id}/resolve/`, { body: { action: "dismiss", notes: notes[r.id] || "" } }), "Report dismissed.")}>Dismiss</button>
                {r.company ? <Link className="btn btn-sm btn-outline-danger" to={`/staff/companies?q=${encodeURIComponent(r.company.name)}`}>Manage company</Link> : <Link className="btn btn-sm btn-outline-danger" to={`/staff/listings?moderation=all&q=${encodeURIComponent(r.internship.title)}`}>Moderate listing</Link>}
              </div>
            )}
          </div>
        )) : <Empty icon="shield-check" title="No complaints" text="Nothing to review right now." />}
      </div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function AdminCategories() {
  useDocumentTitle("Categories");
  const toast = useToast();
  const { data, reload } = useApi<any[]>("/admin/categories/");
  const [editing, setEditing] = useState<any | null>(null);
  const f = useForm<Record<string, any>>({});
  const open = (c: any) => { setEditing(c); f.setValues({ name: c.name || "", icon: c.icon || "briefcase", description: c.description || "", order: c.order ?? 0, is_active: c.is_active ?? true }); f.setErrors({}); };
  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-3"><h1 className="h3 mb-0">Internship categories</h1>{!editing && <button className="btn btn-accent" onClick={() => open({})}><i className="bi bi-plus-lg me-1" />New category</button>}</div>
      {editing && (
        <form className="card mb-4 mw-640" noValidate onSubmit={async (e) => {
          e.preventDefault();
          const body = { ...f.values, order: Number(f.values.order) || 0 };
          try { await f.submit(() => (editing.id ? api(`/admin/categories/${editing.id}/`, { method: "PATCH", body }) : api("/admin/categories/", { body }))); toast("Category saved."); setEditing(null); reload(); } catch { /* inline */ }
        }}>
          <div className="card-header">{editing.id ? "Edit" : "New"} category</div><div className="card-body">
            <FormError text={f.formError} />
            <TextField label="Name" value={f.values.name} onChange={(v) => f.set("name", v)} error={f.errors.name} required />
            <TextField label="Icon" value={f.values.icon} onChange={(v) => f.set("icon", v)} help="A Bootstrap Icons name, e.g. gear, palette, bank." />
            <TextField label="Description" value={f.values.description} onChange={(v) => f.set("description", v)} />
            <TextField label="Order" type="number" value={f.values.order} onChange={(v) => f.set("order", v)} />
            <CheckField label="Active (visible to users)" checked={f.values.is_active} onChange={(v) => f.set("is_active", v)} />
            <div className="d-flex gap-2"><SubmitButton busy={f.busy} className="btn btn-primary">Save</SubmitButton><button type="button" className="btn btn-ghost" onClick={() => setEditing(null)}>Cancel</button></div>
          </div>
        </form>
      )}
      <div className="card"><div className="table-responsive"><table className="table table-hover align-middle">
        <thead><tr><th>Order</th><th>Category</th><th>Listings</th><th>Status</th><th /></tr></thead>
        <tbody>
          {data?.map((c) => <tr key={c.id}><td>{c.order}</td><td><i className={`bi bi-${c.icon} me-2 text-muted`} /><span className="fw-semibold">{c.name}</span><div className="small text-muted">{c.description}</div></td><td>{c.n}</td><td>{c.is_active ? <span className="badge text-bg-success">Active</span> : <span className="badge text-bg-secondary">Hidden</span>}</td><td className="text-end"><button className="btn btn-outline-primary btn-sm" onClick={() => open(c)}>Edit</button></td></tr>)}
        </tbody>
      </table></div>{!data && <Loading />}</div>
    </>
  );
}

export function AdminAuditLogs() {
  useDocumentTitle("Audit logs");
  const [query, update] = useQueryState();
  const { data } = useApi<Paginated<any> & { actions: string[] }>("/admin/audit-logs/", query);
  return (
    <>
      <h1 className="h3 mb-3">Audit logs</h1>
      <div className="d-flex gap-2 flex-wrap align-items-start">
        <div className="flex-grow-1"><SearchBar value={query.q || ""} onSearch={(q) => update({ q })} placeholder="Actor email, target or IP" /></div>
        <div><label className="visually-hidden" htmlFor="al-a">Action</label>
          <select id="al-a" className="form-select" value={query.action || ""} onChange={(e) => update({ action: e.target.value })}>
            <option value="">All actions</option>{data?.actions.map((a) => <option key={a} value={a}>{a}</option>)}
          </select></div>
      </div>
      <div className="card"><div className="table-responsive"><table className="table table-sm table-hover align-middle small">
        <thead><tr><th>Time</th><th>Action</th><th>Actor</th><th>Target</th><th>Details</th><th>IP</th></tr></thead>
        <tbody>
          {data?.results.map((l) => <tr key={l.id}><td className="text-nowrap">{fmtDateTime(l.created_at)}</td><td><code>{l.action}</code></td><td>{l.actor || "system"}</td><td>{(l.target || "").slice(0, 50)}</td><td className="text-muted">{Object.entries(l.metadata || {}).map(([k, v]) => `${k}=${v}`).join(" ")}</td><td className="text-muted">{l.ip || ""}</td></tr>)}
          {data && !data.results.length && <tr><td colSpan={6} className="text-muted">No log entries.</td></tr>}
        </tbody>
      </table></div>{!data && <Loading />}</div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

// ------------------------------------------------------------------ map suggestions

export function AdminContributions() {
  useDocumentTitle("Map suggestions");
  const toast = useToast();
  const [query, update] = useQueryState();
  const status = query.status || "pending";
  const { data, reload } = useApi<{ results: any[] }>("/admin/map-contributions/", { status });
  const [notes, setNotes] = useState<Record<string, string>>({});
  const decide = async (id: string, decision: string) => {
    try { await api(`/admin/map-contributions/${id}/decide/`, { body: { decision, notes: notes[id] || "" } }); toast(`Suggestion ${decision}d.`); reload(); }
    catch (e: any) { toast(e.message, "danger"); }
  };
  const osm = (lat: number, lng: number) => `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=18/${lat}/${lng}`;
  return (
    <>
      <h1 className="h3 mb-1">Map suggestions</h1>
      <p className="text-muted small">Suggestions from users. Approving a location fix for an OpenStreetMap office moves its pin; for missing companies, new branches and wrong information, make the change yourself, then approve so the contributor is thanked.</p>
      <PillTabs items={[{ value: "pending", label: "Pending" }, { value: "approved", label: "Approved" }, { value: "rejected", label: "Rejected" }, { value: "all", label: "All" }]} value={status} onChange={(v) => update({ status: v })} />
      {!data ? <Loading /> : data.results.length ? data.results.map((c) => (
        <div className="card mb-3" key={c.id}>
          <div className="card-body">
            <div className="d-flex justify-content-between flex-wrap gap-2">
              <div>
                <span className="badge text-bg-primary me-2">{c.kind_label}</span>
                <span className="fw-semibold">{c.name || c.company_name || c.place_name}</span>
                {(c.company_name || c.place_name) && c.name && <span className="small text-muted"> · {c.company_name || c.place_name}</span>}
              </div>
              <span className="small text-muted">{c.contributor} · {timeAgo(c.created_at)}</span>
            </div>
            {c.address && <div className="small mt-1">{c.address}</div>}
            {c.website && <div className="small"><a href={c.website} target="_blank" rel="noopener noreferrer nofollow">{c.website}</a></div>}
            {c.details && <div className="small mt-1 fst-italic">“{c.details}”</div>}
            <div className="small mt-1 d-flex gap-3 flex-wrap">
              {c.latitude && <a href={osm(Number(c.latitude), Number(c.longitude))} target="_blank" rel="noopener noreferrer">Suggested spot ({Number(c.latitude).toFixed(5)}, {Number(c.longitude).toFixed(5)})</a>}
              {c.current && <a href={osm(c.current.lat, c.current.lng)} target="_blank" rel="noopener noreferrer">Current pin</a>}
            </div>
            {c.status === "pending" ? (
              <div className="d-flex gap-2 mt-3 flex-wrap align-items-start">
                <input className="form-control form-control-sm flex-grow-1" style={{ maxWidth: 420 }} placeholder="Notes (required to reject)" value={notes[c.id] || ""} onChange={(e) => setNotes({ ...notes, [c.id]: e.target.value })} aria-label="Reviewer notes" />
                <button className="btn btn-success btn-sm" onClick={() => decide(c.id, "approve")}>Approve</button>
                <button className="btn btn-outline-danger btn-sm" onClick={() => decide(c.id, "reject")}>Reject</button>
              </div>
            ) : (
              <div className="small mt-3"><span className={`badge text-bg-${c.status === "approved" ? "success" : "danger"}`}>{c.status_label}</span> {c.reviewer_notes}</div>
            )}
          </div>
        </div>
      )) : <div className="card"><Empty icon="pin-map" title="No suggestions here" /></div>}
    </>
  );
}

// ------------------------------------------------------------------ map claims

export function AdminClaims() {
  useDocumentTitle("Map claims");
  const toast = useToast();
  const [query, update] = useQueryState();
  const status = query.status || "pending";
  const { data, reload } = useApi<Paginated<any>>("/admin/place-claims/", { status, page: query.page });
  const [notes, setNotes] = useState<Record<string, string>>({});
  const decide = async (id: string, decision: string) => {
    try { await api(`/admin/place-claims/${id}/`, { body: { decision, notes: notes[id] || "" } }); toast(`Claim ${decision}d.`); reload(); }
    catch (e: any) { toast(e.message, "danger"); }
  };
  return (
    <>
      <h1 className="h3 mb-1">Map claims</h1>
      <p className="text-muted small">Companies asking to replace a real office (imported from OpenStreetMap) with their InternConnect profile. Check that the account really belongs to that office: same name, website domain, city and verification documents.</p>
      <PillTabs items={[{ value: "pending", label: "Pending" }, { value: "approved", label: "Approved" }, { value: "rejected", label: "Rejected" }, { value: "all", label: "All" }]} value={status} onChange={(v) => update({ status: v })} />
      {!data ? <Loading /> : data.results.length ? data.results.map((c) => (
        <div className="card mb-3" key={c.id}>
          <div className="card-body">
            <div className="row g-3">
              <div className="col-md-6">
                <div className="small text-muted text-uppercase fw-semibold">Office on the map</div>
                <div className="fw-semibold">{c.place.name}</div>
                <div className="small">{[c.place.category, c.place.address, c.place.city].filter(Boolean).join(" · ")}</div>
                {c.place.website && <div className="small"><a href={c.place.website} target="_blank" rel="noopener noreferrer nofollow">{c.place.website}</a></div>}
                <a className="small" href={c.place.osm_url} target="_blank" rel="noopener noreferrer">View on OpenStreetMap</a>
              </div>
              <div className="col-md-6">
                <div className="small text-muted text-uppercase fw-semibold">Claimed by</div>
                <Link className="fw-semibold" to={`/companies/${c.company.slug}`}>{c.company.name}</Link> {c.company.is_verified ? <span className="badge text-bg-success">Verified</span> : <span className="badge text-bg-warning">Not verified</span>}
                <div className="small">{[c.company.account, c.company.city, c.company.website].filter(Boolean).join(" · ")}</div>
                {c.message && <div className="small mt-1 fst-italic">“{c.message}”</div>}
                <div className="small text-muted mt-1">Sent {timeAgo(c.created_at)}</div>
              </div>
            </div>
            {c.status === "pending" ? (
              <div className="d-flex gap-2 mt-3 flex-wrap align-items-start">
                <input className="form-control form-control-sm flex-grow-1" style={{ maxWidth: 420 }} placeholder="Notes (required to reject)" value={notes[c.id] || ""} onChange={(e) => setNotes({ ...notes, [c.id]: e.target.value })} aria-label="Reviewer notes" />
                <button className="btn btn-success btn-sm" onClick={() => decide(c.id, "approve")}>Approve</button>
                <button className="btn btn-outline-danger btn-sm" onClick={() => decide(c.id, "reject")}>Reject</button>
              </div>
            ) : (
              <div className="small mt-3"><span className={`badge text-bg-${c.status === "approved" ? "success" : "danger"}`}>{c.status_label}</span> {c.reviewer_notes}</div>
            )}
          </div>
        </div>
      )) : <div className="card"><Empty icon="geo-alt" title="No claims to review" /></div>}
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

// ------------------------------------------------------------------ review moderation

export function AdminReviews() {
  useDocumentTitle("Reviews");
  const toast = useToast();
  const [query, update] = useQueryState();
  const filter = query.filter || "reported";
  const { data, reload } = useApi<Paginated<any>>("/admin/reviews/", { filter, q: query.q, page: query.page });
  const [notes, setNotes] = useState<Record<string, string>>({});
  const act = async (id: string, action: string) => {
    try { await api(`/admin/reviews/${id}/moderate/`, { body: { action, note: notes[id] || "" } }); toast(action === "hide" ? "Review hidden." : "Review is visible."); reload(); }
    catch (e: any) { toast(e.fields?.note || e.message, "danger"); }
  };
  return (
    <>
      <h1 className="h3 mb-1">Reviews</h1>
      <p className="text-muted small">Reviews with 3 open reports are hidden automatically until you decide. Hide reviews that are fake, abusive, share personal data, or aren't about the company; otherwise restore them.</p>
      <PillTabs items={[{ value: "reported", label: "Reported" }, { value: "hidden", label: "Hidden" }, { value: "all", label: "All" }]} value={filter} onChange={(v) => update({ filter: v })} />
      {!data ? <Loading /> : data.results.length ? data.results.map((r) => (
        <div className="card mb-3" key={r.id}><div className="card-body">
          <div className="d-flex justify-content-between flex-wrap gap-2">
            <div><b>{r.rating}★ {r.title}</b> <span className="small text-muted">on <Link to={`/companies/${r.company.slug}`}>{r.company.name}</Link> · {r.author} ({r.author_account}) · {r.association_label} · {timeAgo(r.created_at)}</span></div>
            <span className={`badge text-bg-${r.is_visible ? "success" : "secondary"}`}>{r.is_visible ? "Visible" : "Hidden"}</span>
          </div>
          <p className="small text-pre-line my-2">{r.body}</p>
          {r.moderation_note && <div className="small text-muted mb-2">Note: {r.moderation_note}</div>}
          {r.reports.length > 0 && (
            <ul className="small mb-2">{r.reports.map((x: any, i: number) => <li key={i}><b>{x.reason}</b>{x.details && ` – ${x.details}`} <span className="text-muted">({x.reporter}, {x.status})</span></li>)}</ul>
          )}
          <div className="d-flex gap-2 flex-wrap">
            <input className="form-control form-control-sm" style={{ maxWidth: 380 }} placeholder="Reason (required to hide; sent to the author)" value={notes[r.id] || ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} aria-label="Moderation note" />
            {r.is_visible || r.open_reports ? <button className="btn btn-sm btn-outline-danger" onClick={() => act(r.id, "hide")}>Hide</button> : null}
            {!r.is_visible ? <button className="btn btn-sm btn-success" onClick={() => act(r.id, "restore")}>Restore</button>
              : r.open_reports > 0 && <button className="btn btn-sm btn-outline-secondary" onClick={() => act(r.id, "dismiss")}>Dismiss reports</button>}
          </div>
        </div></div>
      )) : <div className="card"><Empty icon="star" title="Nothing to moderate" /></div>}
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}
