import Turnstile from "../../components/Turnstile";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { FormError, SubmitButton, TextField } from "../../components/fields";
import GoogleButton from "../../components/GoogleButton";
import { useToast } from "../../components/toast";
import { Loading } from "../../components/ui";
import { api, ApiError } from "../../lib/api";
import { homeFor, useAuth } from "../../lib/auth";
import { useDocumentTitle, useForm } from "../../lib/hooks";
import { useMeta } from "../../lib/meta";
import type { Me } from "../../lib/types";

function AuthLayout({ aside = "Internships from verified companies, near you.", children }: { aside?: string; children: ReactNode }) {
  return (
    <div className="auth-wrap">
      <aside className="auth-aside">
        <div className="hero-grid" />
        <div className="position-relative mw-480">
          <div className="eyebrow mb-2">InternConnect</div>
          <h2 className="h1 fw-bold mb-3">{aside}</h2>
          <ul className="list-unstyled d-grid gap-3 mt-4">
            <li><i className="bi bi-check-circle-fill text-warning me-2" />Every field: engineering to law, pharmacy to hospitality</li>
            <li><i className="bi bi-check-circle-fill text-warning me-2" />Search by city and distance, or work remotely</li>
            <li><i className="bi bi-check-circle-fill text-warning me-2" />Track applications and interviews in one place</li>
            <li><i className="bi bi-check-circle-fill text-warning me-2" />Free for students, always</li>
          </ul>
        </div>
      </aside>
      <div className="auth-main"><div className="auth-card">{children}</div></div>
    </div>
  );
}

/** After any successful login: store session and route to next / role home / onboarding. */
function useFinishLogin() {
  const { acceptLogin } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  return (data: { access: string; user: Me }) => {
    acceptLogin(data);
    const next = sp.get("next");
    if (!data.user.role && !data.user.is_admin) nav(`/onboarding${next ? `?next=${encodeURIComponent(next)}` : ""}`, { replace: true });
    else nav(next && next.startsWith("/") && !next.startsWith("//") ? next : homeFor(data.user), { replace: true });
  };
}

function AltLogins({ onError }: { onError: (m: string) => void }) {
  const finish = useFinishLogin();
  const { config } = useMeta();
  const [sp] = useSearchParams();
  const next = sp.get("next");
  return (
    <>
      <div className="d-grid gap-2">
        <GoogleButton onLogin={finish} onError={onError} />
        {config?.phone_login !== false && (
          <Link className="btn btn-outline-primary" to={`/phone${next ? `?next=${encodeURIComponent(next)}` : ""}`}><i className="bi bi-phone me-2" />Continue with mobile number</Link>
        )}
      </div>
      <div className="or-sep">or use email</div>
    </>
  );
}

export function Login() {
  useDocumentTitle("Sign in");
  const { user, ready } = useAuth();
  const finish = useFinishLogin();
  const [sp] = useSearchParams();
  const f = useForm({ email: "", password: "" });
  const [unverified, setUnverified] = useState<string | null>(null);
  const [captcha, setCaptcha] = useState(false);
  const [ts, setTs] = useState<string | null>(null);
  const [tsKey, setTsKey] = useState(0);
  const toast = useToast();
  if (ready && user) return <Navigate to={homeFor(user)} replace />;
  return (
    <AuthLayout>
      <h1 className="h3 mb-1">Welcome back</h1>
      <p className="text-muted mb-4">New to InternConnect? <Link to={`/signup${sp.get("next") ? `?next=${encodeURIComponent(sp.get("next")!)}` : ""}`}>Create an account</Link></p>
      <AltLogins onError={f.setFormError} />
      <form noValidate onSubmit={async (e) => {
        e.preventDefault();
        setUnverified(null);
        try {
          finish(await f.submit((v) => api("/auth/login/", { body: { ...v, turnstile_token: ts } })));
        } catch (err) {
          if (err instanceof ApiError && err.data?.code === "email_not_verified") setUnverified(err.data.email);
          // After repeated failures the server asks for a bot check before trying again.
          if (err instanceof ApiError && (err.data?.code === "turnstile_required" || err.status === 401)) setCaptcha(true);
          setTsKey((k) => k + 1);
        }
      }}>
        <FormError text={f.formError} />
        {unverified && (
          <div className="alert alert-info small">
            Didn't get the email?{" "}
            <button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={async () => {
              const r = await api("/auth/resend-verification/", { body: { email: unverified } });
              toast(r.detail, "info");
            }}>Resend verification link</button>
          </div>
        )}
        <TextField label="Email" type="email" autoComplete="email" value={f.values.email} onChange={(v) => f.set("email", v)} error={f.errors.email} required />
        <TextField label="Password" type="password" autoComplete="current-password" value={f.values.password} onChange={(v) => f.set("password", v)} error={f.errors.password} required />
        <div className="text-end mb-3"><Link className="small" to="/forgot-password">Forgot password?</Link></div>
        <Turnstile action="login" onToken={setTs} resetKey={tsKey} show={captcha} />
        <SubmitButton busy={f.busy} className="btn btn-accent w-100 btn-lg">Sign in</SubmitButton>
      </form>
    </AuthLayout>
  );
}

function RolePicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <fieldset className="mb-3">
      <legend className="form-label fs-6">I am…</legend>
      <div className="role-options">
        {[["student", "I'm a student / fresher", "mortarboard"], ["company", "I'm hiring interns", "building"]].map(([v, l, ic]) => (
          <label key={v}>
            <input type="radio" name="role" value={v} checked={value === v} onChange={() => onChange(v)} />
            <span><i className={`bi bi-${ic} me-1`} />{l}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function Signup() {
  useDocumentTitle("Create your account");
  const [sp] = useSearchParams();
  const { user, ready } = useAuth();
  const finish = useFinishLogin();
  const nav = useNavigate();
  const f = useForm({ role: sp.get("role") === "company" ? "company" : "student", full_name: "", company_name: "", email: "", password: "" });
  const [ts, setTs] = useState<string | null>(null);
  const [tsKey, setTsKey] = useState(0);
  if (ready && user) return <Navigate to={homeFor(user)} replace />;
  return (
    <AuthLayout aside="Join students and employers across India.">
      <h1 className="h3 mb-1">Create your account</h1>
      <p className="text-muted mb-4">Already registered? <Link to="/login">Sign in</Link></p>
      <AltLogins onError={f.setFormError} />
      <form noValidate onSubmit={async (e) => {
        e.preventDefault();
        try {
          const r = await f.submit((v) => api("/auth/register/", { body: { ...v, turnstile_token: ts } }));
          if (r.access) finish(r);
          else nav(`/check-email?email=${encodeURIComponent(r.email)}`);
        } catch { setTsKey((k) => k + 1); /* errors shown inline */ }
      }}>
        <FormError text={f.formError} />
        <RolePicker value={f.values.role} onChange={(v) => f.set("role", v)} />
        <TextField label="Full name" autoComplete="name" value={f.values.full_name} onChange={(v) => f.set("full_name", v)} error={f.errors.full_name} required />
        {f.values.role === "company" && (
          <TextField label="Company name" autoComplete="organization" value={f.values.company_name} onChange={(v) => f.set("company_name", v)} error={f.errors.company_name} required />
        )}
        <TextField label="Email" type="email" autoComplete="email" value={f.values.email} onChange={(v) => f.set("email", v)} error={f.errors.email} required />
        <TextField label="Password" type="password" autoComplete="new-password" value={f.values.password} onChange={(v) => f.set("password", v)} error={f.errors.password} required help="At least 8 characters. Avoid common or all-number passwords." />
        <p className="small text-muted">By creating an account you agree to our <Link to="/terms">Terms</Link> and <Link to="/privacy">Privacy policy</Link>.</p>
        <Turnstile action="signup" onToken={setTs} resetKey={tsKey} />
        <SubmitButton busy={f.busy} className="btn btn-accent w-100 btn-lg">Create account</SubmitButton>
      </form>
    </AuthLayout>
  );
}

export function CheckEmail() {
  useDocumentTitle("Check your email");
  const [sp] = useSearchParams();
  const email = sp.get("email") || "";
  const toast = useToast();
  return (
    <AuthLayout>
      <div className="empty px-0">
        <div className="ico"><i className="bi bi-envelope-check" /></div>
        <h1 className="h3">Check your inbox</h1>
        <p>We sent a verification link to <strong>{email}</strong>. Open it to activate your account.</p>
        <button className="btn btn-outline-primary" onClick={async () => {
          try { toast((await api("/auth/resend-verification/", { body: { email } })).detail, "info"); }
          catch (e: any) { toast(e.message, "danger"); }
        }}>Resend link</button>
        <div className="mt-3"><Link to="/login">Back to sign in</Link></div>
      </div>
    </AuthLayout>
  );
}

export function VerifyEmail() {
  useDocumentTitle("Verifying email");
  const [sp] = useSearchParams();
  const finish = useFinishLogin();
  const [error, setError] = useState("");
  const done = useRef(false);
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    api("/auth/verify-email/", { body: { token: sp.get("token") || "" } })
      .then(finish)
      .catch((e: ApiError) => setError(e.fields.token || e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <AuthLayout>
      {error ? (
        <div className="empty px-0">
          <div className="ico"><i className="bi bi-x-circle" /></div>
          <h1 className="h4">Verification failed</h1>
          <p>{error}</p>
          <Link className="btn btn-primary" to="/login">Go to sign in</Link>
        </div>
      ) : <Loading label="Verifying your email" />}
    </AuthLayout>
  );
}

export function ForgotPassword() {
  useDocumentTitle("Reset password");
  const f = useForm({ email: "" });
  const [sent, setSent] = useState("");
  const [ts, setTs] = useState<string | null>(null);
  const [tsKey, setTsKey] = useState(0);
  return (
    <AuthLayout>
      <h1 className="h3 mb-1">Reset your password</h1>
      <p className="text-muted mb-4">Enter your account email and we'll send you a reset link.</p>
      {sent ? <div className="alert alert-success">{sent}</div> : (
        <form noValidate onSubmit={async (e) => {
          e.preventDefault();
          try { setSent((await f.submit((v) => api("/auth/password/reset/", { body: { ...v, turnstile_token: ts } }))).detail); } catch { setTsKey((k) => k + 1); }
        }}>
          <FormError text={f.formError} />
          <TextField label="Email" type="email" autoComplete="email" value={f.values.email} onChange={(v) => f.set("email", v)} error={f.errors.email} required />
          <Turnstile action="password_reset" onToken={setTs} resetKey={tsKey} />
          <SubmitButton busy={f.busy} className="btn btn-accent w-100">Send reset link</SubmitButton>
        </form>
      )}
      <div className="mt-3"><Link to="/login">Back to sign in</Link></div>
    </AuthLayout>
  );
}

export function ResetPassword() {
  useDocumentTitle("Choose a new password");
  const [sp] = useSearchParams();
  const finish = useFinishLogin();
  const f = useForm({ password: "", confirm: "" });
  return (
    <AuthLayout>
      <h1 className="h3 mb-4">Choose a new password</h1>
      <form noValidate onSubmit={async (e) => {
        e.preventDefault();
        if (f.values.password !== f.values.confirm) return f.setErrors({ confirm: "Passwords don't match." });
        try {
          finish(await f.submit((v) => api("/auth/password/reset/confirm/", { body: { uid: sp.get("uid"), token: sp.get("token"), password: v.password } })));
        } catch { /* inline */ }
      }}>
        <FormError text={f.formError || f.errors.token} />
        <TextField label="New password" type="password" autoComplete="new-password" value={f.values.password} onChange={(v) => f.set("password", v)} error={f.errors.password} required />
        <TextField label="Confirm password" type="password" autoComplete="new-password" value={f.values.confirm} onChange={(v) => f.set("confirm", v)} error={f.errors.confirm} required />
        <SubmitButton busy={f.busy} className="btn btn-accent w-100">Save password &amp; sign in</SubmitButton>
      </form>
    </AuthLayout>
  );
}

export function PhoneLogin() {
  useDocumentTitle("Continue with mobile");
  const finish = useFinishLogin();
  const { user, ready } = useAuth();
  const [phone, setPhone] = useState<string | null>(null);
  const f = useForm({ phone: "", code: "" });
  const toast = useToast();
  const [ts, setTs] = useState<string | null>(null);
  const [tsKey, setTsKey] = useState(0);
  if (ready && user) return <Navigate to={homeFor(user)} replace />;
  return (
    <AuthLayout>
      {!phone ? (
        <>
          <h1 className="h3 mb-1">Continue with your mobile</h1>
          <p className="text-muted mb-4">We'll text you a 6-digit code. New here? We'll create your account automatically.</p>
          <form noValidate onSubmit={async (e) => {
            e.preventDefault();
            try { setPhone((await f.submit((v) => api("/auth/otp/request/", { body: { phone: v.phone, turnstile_token: ts } }))).phone); } catch { setTsKey((k) => k + 1); }
          }}>
            <FormError text={f.formError} />
            <TextField label="Mobile number" type="tel" inputMode="tel" autoComplete="tel" placeholder="98765 43210" value={f.values.phone} onChange={(v) => f.set("phone", v)} error={f.errors.phone} help="Indian numbers can be entered without +91." required />
            <Turnstile action="otp" onToken={setTs} resetKey={tsKey} />
            <SubmitButton busy={f.busy} className="btn btn-accent w-100 btn-lg">Send code</SubmitButton>
          </form>
          <div className="or-sep">or</div>
          <Link className="btn btn-outline-primary w-100" to="/login"><i className="bi bi-envelope me-2" />Use email instead</Link>
          <p className="small text-muted mt-3 mb-0">Standard SMS rates may apply. Codes expire after 5 minutes.</p>
        </>
      ) : (
        <>
          <h1 className="h3 mb-1">Enter verification code</h1>
          <p className="text-muted mb-4">Sent to <strong>{phone}</strong>. <button className="btn btn-link p-0 align-baseline" onClick={() => setPhone(null)}>Change number</button></p>
          <form noValidate onSubmit={async (e) => {
            e.preventDefault();
            try { finish(await f.submit((v) => api("/auth/otp/verify/", { body: { phone, code: v.code } }))); } catch { /* inline */ }
          }}>
            <FormError text={f.formError} />
            <TextField label="6-digit code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.values.code} onChange={(v) => f.set("code", v.replace(/\D/g, ""))} error={f.errors.code} required />
            <SubmitButton busy={f.busy} className="btn btn-accent w-100 btn-lg">Verify</SubmitButton>
          </form>
          <div className="text-center mt-3">
            <Turnstile action="otp" onToken={setTs} resetKey={tsKey} />
            <button className="btn btn-link" onClick={async () => {
              try { await api("/auth/otp/request/", { body: { phone, turnstile_token: ts } }); toast("A new code has been sent."); }
              catch (e: any) { toast((e as ApiError).fields.phone || e.message, "danger"); }
              finally { setTsKey((k) => k + 1); }
            }}>Didn't get it? Resend code</button>
          </div>
        </>
      )}
    </AuthLayout>
  );
}

export function Onboarding() {
  useDocumentTitle("Welcome");
  const { user, setUser, ready } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const f = useForm({ role: "student", full_name: user?.full_name || "", company_name: "" });
  const submitted = useRef(false);
  if (ready && !user) return <Navigate to="/login" replace />;
  if (user && (user.role || user.is_admin) && !submitted.current) return <Navigate to={homeFor(user)} replace />;
  return (
    <AuthLayout>
      <h1 className="h3 mb-1">One last step</h1>
      <p className="text-muted mb-4">Tell us how you'll use InternConnect.</p>
      <form noValidate onSubmit={async (e) => {
        e.preventDefault();
        try {
          const me = await f.submit((v) => api<Me>("/me/role/", { body: v }));
          submitted.current = true;
          setUser(me);
          const next = sp.get("next");
          nav(next && next.startsWith("/") ? next : me.role === "company" ? "/company/profile" : "/student/profile", { replace: true });
        } catch { /* inline */ }
      }}>
        <FormError text={f.formError} />
        <RolePicker value={f.values.role} onChange={(v) => f.set("role", v)} />
        <TextField label="Full name" value={f.values.full_name} onChange={(v) => f.set("full_name", v)} error={f.errors.full_name} required />
        {f.values.role === "company" && <TextField label="Company name" value={f.values.company_name} onChange={(v) => f.set("company_name", v)} error={f.errors.company_name} required />}
        <SubmitButton busy={f.busy} className="btn btn-accent w-100 btn-lg">Continue</SubmitButton>
      </form>
    </AuthLayout>
  );
}
