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
  transit_directions?: boolean;
  google_routes?: boolean;
}

const MetaContext = createContext<{ meta: Meta | null; config: AuthConfig | null; error: string | null }>({
  meta: null,
  config: null,
  error: null,
});

export function MetaProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    Promise.all([api<Meta>("/meta/", { auth: false }), api<AuthConfig>("/auth/config/", { auth: false })])
      .then(([m, c]) => {
        setMeta(m);
        setConfig(c);
      })
      .catch(() => setError("We couldn't reach the InternConnect server. Please refresh in a moment."));
  }, []);
  return <MetaContext.Provider value={{ meta, config, error }}>{children}</MetaContext.Provider>;
}

export function useMeta() {
  return useContext(MetaContext);
}

export function label(options: Option[] | undefined, value: string | null | undefined) {
  return options?.find((o) => o.value === value)?.label ?? value ?? "";
}
