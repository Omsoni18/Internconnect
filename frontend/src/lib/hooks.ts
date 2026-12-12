import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError } from "./api";
import { useAuth } from "./auth";

/**
 * Fetch JSON from the API; refetches when `path`/params or the signed-in user change.
 * Waits until the session has been restored so personalised data (saved flags, own
 * application, distance from the student's city) is never fetched anonymously by mistake.
 */
export function useApi<T = any>(path: string | null, params?: Record<string, any>) {
  const { ready, user } = useAuth();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(!!path);
  const key = path && ready ? `${user?.id ?? "anon"}|${path}${JSON.stringify(params || {})}` : null;
  const seq = useRef(0);

  const load = useCallback(async () => {
    if (!key || !path) return;
    const id = ++seq.current;
    setLoading(true);
    try {
      const d = await api<T>(path, { params });
      if (id === seq.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (id === seq.current) setError(e as ApiError);
    } finally {
      if (id === seq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(() => {
    load();
  }, [load]);

  return { data, setData, error, loading, reload: load };
}

/** Simple controlled form state + API field errors. */
export function useForm<T extends Record<string, any>>(initial: T) {
  const [values, setValues] = useState<T>(initial);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string>("");

  const set = useCallback((name: keyof T, value: any) => {
    setValues((v) => ({ ...v, [name]: value }));
    setErrors((e) => ({ ...e, [name as string]: "" }));
  }, []);

  const submit = useCallback(
    async (fn: (v: T) => Promise<any>) => {
      setBusy(true);
      setErrors({});
      setFormError("");
      try {
        return await fn(values);
      } catch (e) {
        if (e instanceof ApiError) {
          const f = e.fields;
          setErrors(f);
          if (!Object.keys(f).length || e.data?.detail) setFormError(e.message);
        } else setFormError("Something went wrong. Please try again.");
        throw e;
      } finally {
        setBusy(false);
      }
    },
    [values],
  );

  return { values, setValues, set, errors, setErrors, busy, formError, setFormError, submit };
}

/** Read/write URL query params as a plain object. */
export function useQueryState() {
  const [sp, setSp] = useSearchParams();
  const obj: Record<string, any> = {};
  sp.forEach((v, k) => {
    if (obj[k] !== undefined) obj[k] = ([] as string[]).concat(obj[k], v);
    else obj[k] = v;
  });
  // Applied to the latest parameters (not the ones this render saw), so two updates close
  // together - e.g. a debounced search box and a click - never undo each other.
  const setLatest = useRef(setSp);
  setLatest.current = setSp;  // react-router's setter sees the parameters of the render it came from
  const update = useCallback(
    (patch: Record<string, any>, resetPage = true) => {
      setLatest.current((prev) => {
        const next = new URLSearchParams(prev);
        if (resetPage) next.delete("page");
        for (const [k, v] of Object.entries(patch)) {
          next.delete(k);
          if (Array.isArray(v)) v.forEach((x) => next.append(k, x));
          else if (v !== undefined && v !== null && v !== "") next.set(k, String(v));
        }
        return next;
      });
    },
    [],
  );
  return [obj, update, setSp] as const;
}

export function useDocumentTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · InternConnect` : "InternConnect · Internships across India";
  }, [title]);
}
