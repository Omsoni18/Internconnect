import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { useMeta } from "../lib/meta";
import type { Place } from "../lib/types";

/**
 * Type-to-search picker for any Indian city, town, village or locality (about 5.5 lakh places,
 * from /geo/places/). Major cities match instantly from the app's reference data; everything else
 * comes from the server as you type. The value is the place id (string), like a <select>.
 */
const labelCache = new Map<string, Place>();
const KIND_LABEL: Record<string, string> = { city: "City", town: "Town", village: "Village", locality: "Area" };

export async function fetchPlace(id: string | number): Promise<Place | null> {
  const key = String(id);
  if (labelCache.has(key)) return labelCache.get(key)!;
  try {
    const p = await api<Place>(`/geo/places/${key}/`);
    labelCache.set(key, p);
    return p;
  } catch { return null; }
}

export default function PlaceField({
  label, value, onChange, error, help, required, placeholder = "Type a city, town or village", className,
  state, hideLabel, clearable = true, autoFocus,
}: {
  label: ReactNode;
  value: string | number | null | undefined;
  onChange: (id: string, place: Place | null) => void;
  error?: string;
  help?: ReactNode;
  required?: boolean;
  placeholder?: string;
  className?: string;
  /** limit suggestions to one state */
  state?: string;
  hideLabel?: boolean;
  clearable?: boolean;
  autoFocus?: boolean;
}) {
  const id = useId();
  const listId = `${id}-list`;
  const { meta } = useMeta();
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Place[]>([]);
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  const box = useRef<HTMLDivElement>(null);

  // Show the chosen place's full name ("Dabhoi, Vadodara, Gujarat").
  useEffect(() => {
    if (!value) { setText(""); return; }
    const major = meta?.cities.find((c) => String(c.id) === String(value));
    if (major) { setText(`${major.name}, ${major.state}`); return; }
    let live = true;
    fetchPlace(value).then((p) => { if (live && p) setText(p.label); });
    return () => { live = false; };
  }, [value, meta]);

  // Close when clicking elsewhere.
  useEffect(() => {
    const onDoc = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const search = (q: string) => {
    const n = ++seq.current;
    const needle = q.trim().toLowerCase();
    // Instant: the major cities shipped with the app.
    const local: Place[] = (meta?.cities || [])
      .filter((c) => needle && c.name.toLowerCase().startsWith(needle) && (!state || c.state === state))
      .slice(0, 5)
      .map((c) => ({ id: c.id, name: c.name, district: c.district || "", state: c.state, kind: "city", label: `${c.name}, ${c.state}`,
        population: null, is_major: true, lat: Number(c.latitude), lng: Number(c.longitude) }));
    setItems(local);
    setActive(0);
    if (needle.length < 2) { setBusy(false); return; }
    setBusy(true);
    window.setTimeout(async () => {
      if (n !== seq.current) return;
      try {
        const r = await api<{ results: Place[] }>("/geo/places/", { params: { q: q.trim(), state: state || "", limit: "12" } });
        if (n !== seq.current) return;
        r.results.forEach((p) => labelCache.set(String(p.id), p));
        const seen = new Set(local.map((p) => p.id));
        setItems([...local, ...r.results.filter((p) => !seen.has(p.id))].slice(0, 12));
      } catch { /* keep the instant matches */ }
      finally { if (n === seq.current) setBusy(false); }
    }, 180);
  };

  const pick = (p: Place) => {
    labelCache.set(String(p.id), p);
    setText(p.label);
    setOpen(false);
    onChange(String(p.id), p);
  };

  return (
    <div className={className ?? "mb-3"} ref={box}>
      <label className={`form-label ${hideLabel ? "visually-hidden" : ""}`} htmlFor={id}>
        {label}{required && <span className="req" aria-hidden="true"> *</span>}
      </label>
      <div className="place-field">
        <i className="bi bi-geo-alt place-field-icon" aria-hidden="true" />
        <input
          id={id}
          className={`form-control ${error ? "is-invalid" : ""}`}
          value={text}
          placeholder={placeholder}
          autoComplete="off"
          autoFocus={autoFocus}
          role="combobox"
          aria-expanded={open && items.length > 0}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-invalid={!!error}
          aria-required={required}
          onFocus={() => { if (text && !value) { setOpen(true); search(text); } }}
          onChange={(e) => { setText(e.target.value); setOpen(true); search(e.target.value); if (value) onChange("", null); }}
          onKeyDown={(e) => {
            if (!open || !items.length) return;
            if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, items.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
            else if (e.key === "Enter") { e.preventDefault(); pick(items[active]); }
            else if (e.key === "Escape") setOpen(false);
          }}
        />
        {busy && <span className="spinner-border spinner-border-sm place-field-busy" aria-hidden="true" />}
        {clearable && value && !busy && (
          <button type="button" className="place-field-clear" aria-label="Clear place" onClick={() => { setText(""); onChange("", null); }}>
            <i className="bi bi-x-lg" />
          </button>
        )}
        {open && (items.length > 0 || (text.trim().length >= 2 && !busy)) && (
          <ul className="place-suggest" id={listId} role="listbox">
            {items.map((p, i) => (
              <li key={p.id} role="option" aria-selected={i === active}>
                <button type="button" className={i === active ? "active" : ""} onMouseEnter={() => setActive(i)} onClick={() => pick(p)}>
                  <span className="fw-semibold">{p.name}</span>
                  <span className="text-muted small d-block text-truncate">{[p.district !== p.name ? p.district : "", p.state].filter(Boolean).join(", ")}</span>
                  <span className="place-kind">{KIND_LABEL[p.kind] || ""}</span>
                </button>
              </li>
            ))}
            {!items.length && <li className="px-3 py-2 small text-muted">No place found. Check the spelling, or try the nearest town.</li>}
          </ul>
        )}
      </div>
      {error && <div className="invalid-feedback d-block">{error}</div>}
      {help && !error && <div className="form-text">{help}</div>}
    </div>
  );
}

/** The place for an id (major cities resolve instantly; others are fetched once and cached). */
export function usePlace(id: string | number | null | undefined): Place | null {
  const { meta } = useMeta();
  const [place, setPlace] = useState<Place | null>(null);
  useEffect(() => {
    if (!id) { setPlace(null); return; }
    const c = meta?.cities.find((x) => String(x.id) === String(id));
    if (c) {
      setPlace({ id: c.id, name: c.name, district: c.district || "", state: c.state, kind: "city", label: `${c.name}, ${c.state}`,
        population: null, is_major: true, lat: Number(c.latitude), lng: Number(c.longitude) });
      return;
    }
    let live = true;
    fetchPlace(id).then((p) => { if (live) setPlace(p); });
    return () => { live = false; };
  }, [id, meta]);
  return place;
}
