import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useMeta } from "../lib/meta";

declare global {
  interface Window {
    google?: any;
  }
}

let gsiPromise: Promise<void> | null = null;
function loadGsi() {
  if (!gsiPromise) {
    gsiPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "https://accounts.google.com/gsi/client";
      s.async = true;
      s.onload = () => resolve();
      s.onerror = () => reject(new Error("Could not load Google sign-in"));
      document.head.appendChild(s);
    });
  }
  return gsiPromise;
}

/**
 * Google Identity Services button. Google returns a signed ID token ("credential")
 * which the Django backend verifies (signature, audience, issuer, expiry, email_verified).
 * Renders nothing when the backend has no GOOGLE_OAUTH_CLIENT_ID configured.
 */
export default function GoogleButton({ onLogin, onError }: { onLogin: (data: any) => void; onError: (msg: string) => void }) {
  const { config } = useMeta();
  const ref = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const clientId = config?.google_client_id;

  useEffect(() => {
    if (!clientId || !ref.current) return;
    let cancelled = false;
    loadGsi()
      .then(() => {
        if (cancelled || !window.google || !ref.current) return;
        window.google.accounts.id.initialize({
          client_id: clientId,
          ux_mode: "popup",
          callback: async (resp: { credential: string }) => {
            try {
              onLogin(await api("/auth/google/", { body: { credential: resp.credential } }));
            } catch (e: any) {
              onError(e.message);
            }
          },
        });
        window.google.accounts.id.renderButton(ref.current, {
          theme: "outline", size: "large", text: "continue_with", shape: "rectangular",
          width: Math.min(ref.current.offsetWidth || 360, 400),
        });
      })
      .catch(() => setFailed(true));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clientId]);

  if (!clientId) return null;
  if (failed) return <div className="small text-muted text-center">Google sign-in is unavailable right now.</div>;
  return <div className="gsi-wrap w-100" ref={ref} />;
}
