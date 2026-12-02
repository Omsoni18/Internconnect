import { useEffect, useRef } from "react";
import { useMeta } from "../lib/meta";

/**
 * Cloudflare Turnstile bot check. Renders nothing unless the backend reports a site key
 * (TURNSTILE_SITE_KEY + TURNSTILE_SECRET_KEY on the server). Tokens are single-use, so give the
 * component a new `resetKey` after every submit attempt.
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
      s.onerror = () => reject(new Error("Couldn't load the security check."));
      document.head.appendChild(s);
    });
  }
  return window.__tsLoading;
}

export function useTurnstileEnabled() {
  const { config } = useMeta();
  return !!config?.turnstile_site_key;
}

export default function Turnstile({ action, onToken, resetKey = 0, show = true }: {
  action: string; onToken: (token: string | null) => void; resetKey?: number; show?: boolean;
}) {
  const { config } = useMeta();
  const siteKey = config?.turnstile_site_key;
  const el = useRef<HTMLDivElement>(null);
  const cb = useRef(onToken);
  cb.current = onToken;

  useEffect(() => {
    if (!siteKey || !show || !el.current) return;
    let id: string | undefined;
    let live = true;
    cb.current(null);
    loadScript().then(() => {
      if (!live || !el.current) return;
      id = window.turnstile.render(el.current, {
        sitekey: siteKey, action, theme: "light", size: "flexible",
        callback: (t: string) => cb.current(t),
        "expired-callback": () => cb.current(null),
        "error-callback": () => cb.current(null),
      });
    }).catch(() => cb.current(null));
    return () => { live = false; if (id && window.turnstile) window.turnstile.remove(id); };
  }, [siteKey, action, resetKey, show]);

  if (!siteKey || !show) return null;
  return <div className="mb-3" ref={el} aria-label="Security check" />;
}
