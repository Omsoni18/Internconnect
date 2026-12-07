import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import type { Category, City, Option } from "./types";

export interface Meta {
  categories: Category[];
  cities: City[];
  states: string[];
  choices: Record<string, Option[]>;
}
export interface AuthConfig {
  google_client_id: string | null;
  phone_login: boolean;
  email_verification: string;
  turnstile_site_key?: string | null;
}

const MetaContext = createContext<{ meta: Meta | null; config: AuthConfig | null; error: string | null }>({
  meta: null,
  config: null,
  error: null,
});

// The lists (states, cities, fields, options) rarely change: keep the last copy on the device so
// dropdowns are filled at once, even while the server is waking up, then refresh it in the background.
const CACHE_KEY = "ic-meta-v1";
function cached(): { meta: Meta; config: AuthConfig } | null {
  try {
    const v = JSON.parse(localStorage.getItem(CACHE_KEY) || "null");
    return v?.meta?.states && v?.config ? v : null;
  } catch { return null; }
}

export function MetaProvider({ children }: { children: ReactNode }) {
  const [initial] = useState(cached);
  const [meta, setMeta] = useState<Meta | null>(initial?.meta ?? null);
  const [config, setConfig] = useState<AuthConfig | null>(initial?.config ?? null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    let timer: number | undefined;
    const load = (attempt: number) => {
      Promise.all([api<Meta>("/meta/", { auth: false }), api<AuthConfig>("/auth/config/", { auth: false })])
        .then(([m, c]) => {
          if (!live) return;
          setMeta(m);
          setConfig(c);
          setError(null);
          try { localStorage.setItem(CACHE_KEY, JSON.stringify({ meta: m, config: c })); } catch { /* storage full or private mode */ }
        })
        .catch(() => {
          if (!live) return;
          // The free server may be starting up: keep trying (5 s, 10 s, 20 s … up to 1 min apart).
          if (!initial && attempt >= 2) setError("We couldn't reach the InternConnect server yet. Still trying…");
          timer = window.setTimeout(() => load(attempt + 1), Math.min(60000, 5000 * 2 ** attempt));
        });
    };
    load(0);
    return () => { live = false; window.clearTimeout(timer); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return <MetaContext.Provider value={{ meta, config, error }}>{children}</MetaContext.Provider>;
}

export function useMeta() {
  return useContext(MetaContext);
}

export function label(options: Option[] | undefined, value: string | null | undefined) {
  return options?.find((o) => o.value === value)?.label ?? value ?? "";
}
