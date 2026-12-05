import { useCallback, useEffect, useRef, useState } from "react";
import { useMeta } from "../lib/meta";

/**
 * Cloudflare Turnstile bot check. Renders nothing unless the backend reports a site key
 * (TURNSTILE_SITE_KEY + TURNSTILE_SECRET_KEY on the server). The token is only a ticket: the
 * server verifies it with Cloudflare. Tokens are single-use, so give the component a new
 * `resetKey` after every submit attempt.
 */
declare global {
  interface Window { turnstile?: any; __tsLoading?: Promise<void> }
}

function loadScript(): Promise<void> {
  if (window.turnstile) return Promise.resolve();
  if (!window.__tsLoading) {
    window.__tsLoading = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      s.async = true;
      s.onload = () => resolve();
      s.onerror = () => { window.__tsLoading = undefined; s.remove(); reject(new Error("load failed")); };
      document.head.appendChild(s);
    });
  }
  return window.__tsLoading;
}

export function useTurnstileEnabled() {
  const { config } = useMeta();
  return !!config?.turnstile_site_key;
}

type Status = "loading" | "ready" | "solved" | "expired" | "error";

const MESSAGES: Record<Status, string> = {
  loading: "Loading the security check…",
  ready: "Checking your browser… if a box appears, tick it.",
  solved: "Security check complete.",
  expired: "The security check expired. Please complete it again.",
  error: "The security check couldn't load. Check your connection and try again.",
};

export default function Turnstile({ action, onToken, resetKey = 0, show = true }: {
  action: string; onToken: (token: string | null) => void; resetKey?: number; show?: boolean;
}) {
  const { config } = useMeta();
  const siteKey = config?.turnstile_site_key;
  const el = useRef<HTMLDivElement>(null);
  const cb = useRef(onToken);
  cb.current = onToken;
  const [status, setStatus] = useState<Status>("loading");
  const [retry, setRetry] = useState(0);
  const again = useCallback(() => setRetry((n) => n + 1), []);

  useEffect(() => {
    if (!siteKey || !show || !el.current) return;
    let id: string | undefined;
    let live = true;
    cb.current(null);
    setStatus("loading");
    loadScript().then(() => {
      if (!live || !el.current) return;
      id = window.turnstile.render(el.current, {
        sitekey: siteKey, action, theme: "light", size: "flexible", language: "auto",
        "refresh-expired": "auto",
        callback: (t: string) => { cb.current(t); setStatus("solved"); },
        "expired-callback": () => { cb.current(null); setStatus("expired"); },
        "timeout-callback": () => { cb.current(null); setStatus("expired"); },
        "error-callback": () => { cb.current(null); setStatus("error"); return true; },
        "unsupported-callback": () => { cb.current(null); setStatus("error"); },
      });
      setStatus((st) => (st === "loading" ? "ready" : st));  // most visitors pass without clicking
    }).catch(() => { if (live) { cb.current(null); setStatus("error"); } });
    return () => { live = false; if (id && window.turnstile) window.turnstile.remove(id); };
  }, [siteKey, action, resetKey, show, retry]);

  if (!siteKey || !show) return null;
  const tone = status === "error" || status === "expired" ? "text-danger" : status === "solved" ? "text-success" : "text-muted";
  return (
    <div className="turnstile mb-3" role="group" aria-label="Security check">
      <div ref={el} className="turnstile-widget" />
      <div className={`turnstile-status small ${tone}`} role="status" aria-live="polite">
        {status === "loading" && <span className="spinner-border spinner-border-sm me-2" aria-hidden="true" />}
        {MESSAGES[status]}
        {(status === "error" || status === "expired") && (
          <button type="button" className="btn btn-link btn-sm p-0 ms-2 align-baseline" onClick={again}>Try again</button>
        )}
      </div>
    </div>
  );
}
