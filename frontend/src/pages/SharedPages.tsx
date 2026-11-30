import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckField, FormError, SubmitButton, TextField } from "../components/fields";
import { useToast } from "../components/toast";
import { Empty, Loading, Pagination, PillTabs } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { timeAgo } from "../lib/format";
import { useApi, useDocumentTitle, useForm, useQueryState } from "../lib/hooks";
import type { Me, Notification, Paginated } from "../lib/types";

export function Notifications() {
  useDocumentTitle("Notifications");
  const nav = useNavigate();
  const { reloadUser } = useAuth();
  const [query, update] = useQueryState();
  const { data, reload } = useApi<Paginated<Notification> & { unread: number }>("/notifications/", {
    unread: query.show === "unread" ? 1 : undefined, kind: query.kind, page: query.page,
  });
  const refresh = () => { reload(); reloadUser(); };
  const tabs = [
    { value: "", label: "All" }, { value: "unread", label: `Unread${data?.unread ? ` (${data.unread})` : ""}` },
    { value: "application", label: "Applications" }, { value: "interview", label: "Interviews" },
    { value: "message", label: "Messages" }, { value: "verification", label: "Verification" }, { value: "listing", label: "Listings" },
  ];
  const tab = query.show === "unread" ? "unread" : query.kind || "";
  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
        <h1 className="h3 mb-0">Notifications</h1>
        {!!data?.unread && <button className="btn btn-outline-primary btn-sm" onClick={async () => { await api("/notifications/read_all/", { method: "POST" }); refresh(); }}><i className="bi bi-check2-all me-1" />Mark all as read</button>}
      </div>
      <PillTabs items={tabs} value={tab} onChange={(v) => update(v === "unread" ? { show: "unread", kind: "" } : { kind: v, show: "" })} />
      <div className="card">
        {!data ? <Loading /> : data.results.length ? data.results.map((n) => (
          <div className={`list-row notif ${n.is_read ? "" : "unread"} align-items-start`} key={n.id}>
            <div className="ico"><i className={`bi bi-${n.icon}`} /></div>
            <div className="flex-grow-1 min-w-0">
              <button className="btn-link-plain fw-semibold" onClick={async () => {
                if (!n.is_read) await api(`/notifications/${n.id}/read/`, { method: "POST" });
                reloadUser();
                if (n.link && n.link.startsWith("/") && !n.link.startsWith("//")) nav(n.link);
                else reload();
              }}>{n.title}</button>
              {n.message && <div className="small text-muted text-pre-line">{n.message}</div>}
              <div className="small text-muted mt-1">{timeAgo(n.created_at)}</div>
            </div>
            <button className="btn btn-ghost btn-sm" aria-label="Delete notification" onClick={async () => { await api(`/notifications/${n.id}/`, { method: "DELETE" }); refresh(); }}><i className="bi bi-x-lg" /></button>
          </div>
        )) : <Empty icon="bell" title="You're all caught up" text="Updates on applications, interviews and messages will appear here." />}
      </div>
      {data && <Pagination page={data.page} pages={data.num_pages} onPage={(p) => update({ page: p }, false)} />}
    </>
  );
}

export function Settings() {
  useDocumentTitle("Settings");
  const { user, setUser, logout } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const s = useForm({ full_name: "", email_notifications: true });
  const pw = useForm({ current_password: "", new_password: "" });
  const [phone, setPhone] = useState("");
  const [otpFor, setOtpFor] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [phoneErr, setPhoneErr] = useState("");
  const [confirm, setConfirm] = useState("");
  useEffect(() => { if (user) s.setValues({ full_name: user.full_name, email_notifications: user.email_notifications }); /* eslint-disable-next-line */ }, [user?.id]);
  if (!user) return <Loading />;

  return (
    <>
      <h1 className="h3 mb-4">Account settings</h1>
      <form className="card mb-4" onSubmit={async (e) => {
        e.preventDefault();
        try { setUser(await s.submit((v) => api<Me>("/me/", { method: "PATCH", body: v }))); toast("Settings saved."); } catch { /* inline */ }
      }}>
        <div className="card-header">Profile &amp; notifications</div>
        <div className="card-body">
          <FormError text={s.formError} />
          <TextField label="Full name" value={s.values.full_name} onChange={(v) => s.set("full_name", v)} error={s.errors.full_name} required />
          <CheckField label="Email me about applications, interviews and messages" checked={s.values.email_notifications} onChange={(v) => s.set("email_notifications", v)} />
          <SubmitButton busy={s.busy} className="btn btn-primary">Save</SubmitButton>
        </div>
      </form>

      <div className="card mb-4">
        <div className="card-header">Sign-in methods</div>
        <div className="list-row"><i className="bi bi-envelope fs-5 text-muted" /><div className="flex-grow-1"><div className="fw-semibold">Email</div><div className="small text-muted">{user.email || "No email added"} {user.email && (user.email_verified ? <span className="chip chip-green">Verified</span> : <span className="chip chip-orange">Not verified</span>)}</div></div></div>
        <div className="list-row flex-wrap">
          <i className="bi bi-phone fs-5 text-muted" />
          <div className="flex-grow-1"><div className="fw-semibold">Mobile number</div><div className="small text-muted">{user.phone ? <>{user.phone} {user.phone_verified && <span className="chip chip-green">Verified</span>}</> : "Add a number to sign in with an SMS code."}</div></div>
          {!otpFor ? (
            <form className="d-flex gap-2 align-items-start" onSubmit={async (e) => {
              e.preventDefault();
              setPhoneErr("");
              try { setOtpFor((await api("/me/phone/request/", { body: { phone } })).phone); }
              catch (err) { setPhoneErr((err as ApiError).fields.phone || (err as ApiError).message); }
            }}>
              <div>
                <label className="visually-hidden" htmlFor="link-phone">Mobile number</label>
                <input id="link-phone" className={`form-control form-control-sm ${phoneErr ? "is-invalid" : ""}`} type="tel" inputMode="tel" placeholder="98765 43210" value={phone} onChange={(e) => setPhone(e.target.value)} required />
                {phoneErr && <div className="invalid-feedback d-block">{phoneErr}</div>}
              </div>
              <button className="btn btn-outline-primary btn-sm text-nowrap">{user.phone ? "Change" : "Verify"}</button>
            </form>
          ) : (
            <form className="d-flex gap-2 align-items-start" onSubmit={async (e) => {
              e.preventDefault();
              try { setUser(await api<Me>("/me/phone/verify/", { body: { phone: otpFor, code } })); setOtpFor(null); setCode(""); toast("Mobile number verified."); }
              catch (err) { setPhoneErr((err as ApiError).fields.code || (err as ApiError).message); }
            }}>
              <div>
                <label className="visually-hidden" htmlFor="link-code">Code</label>
                <input id="link-code" className={`form-control form-control-sm ${phoneErr ? "is-invalid" : ""}`} inputMode="numeric" maxLength={6} placeholder={`Code sent to ${otpFor}`} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required />
                {phoneErr && <div className="invalid-feedback d-block">{phoneErr}</div>}
              </div>
              <button className="btn btn-primary btn-sm">Confirm</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOtpFor(null)}>Cancel</button>
            </form>
          )}
        </div>
      </div>

      <form className="card mb-4" onSubmit={async (e) => {
        e.preventDefault();
        try { await pw.submit((v) => api("/me/password/", { body: v })); pw.setValues({ current_password: "", new_password: "" }); setUser({ ...user, has_password: true }); toast("Password updated."); } catch { /* inline */ }
      }}>
        <div className="card-header">{user.has_password ? "Change password" : "Set a password"}</div>
        <div className="card-body">
          {!user.has_password && <p className="small text-muted">You sign in with Google or a mobile code. Set a password to also sign in with your email.</p>}
          <FormError text={pw.formError} />
          <div className="row gx-3">
            {user.has_password && <div className="col-md-6"><TextField label="Current password" type="password" autoComplete="current-password" value={pw.values.current_password} onChange={(v) => pw.set("current_password", v)} error={pw.errors.current_password} required /></div>}
            <div className="col-md-6"><TextField label="New password" type="password" autoComplete="new-password" value={pw.values.new_password} onChange={(v) => pw.set("new_password", v)} error={pw.errors.new_password} required /></div>
          </div>
          <SubmitButton busy={pw.busy} className="btn btn-primary">Update password</SubmitButton>
        </div>
      </form>

      <div className="card border-danger-subtle">
        <div className="card-header text-danger">Delete account</div>
        <div className="card-body">
          <p className="text-muted small">Your account will be deactivated, open listings closed and you'll be signed out everywhere. Contact support to permanently erase your data.</p>
          <form className="d-flex gap-2 flex-wrap" onSubmit={async (e) => {
            e.preventDefault();
            if (!window.confirm("Deactivate your account?")) return;
            try { await api("/me/deactivate/", { body: { confirm } }); await logout().catch(() => {}); toast("Your account has been deactivated."); nav("/"); }
            catch (err: any) { toast(err.message, "danger"); }
          }}>
            <label className="visually-hidden" htmlFor="del-confirm">Type DELETE to confirm</label>
            <input id="del-confirm" className="form-control mw-480" placeholder='Type "DELETE" to confirm' value={confirm} onChange={(e) => setConfirm(e.target.value)} />
            <button className="btn btn-outline-danger" disabled={confirm !== "DELETE"}>Deactivate account</button>
          </form>
        </div>
      </div>
    </>
  );
}
