import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { GeoResult } from "../lib/maps";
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

type Row = Place & { source?: "map" };
type Browse = { state?: string; district?: string };

/** Fixed-position box for the dropdown, so it is never clipped by a card or panel and stays on screen. */
function useDropdownBox(anchor: React.RefObject<HTMLElement | null>, open: boolean) {
  const [style, setStyle] = useState<React.CSSProperties>({});
  useEffect(() => {
    if (!open) return;
    const place = () => {
      const r = anchor.current?.getBoundingClientRect();
      if (!r) return;
      const vw = window.innerWidth, vh = window.innerHeight;
      const width = Math.min(Math.max(r.width, 300), vw - 16);
      const left = Math.min(Math.max(8, r.left), vw - width - 8);
      const below = vh - r.bottom - 12, above = r.top - 12;
      const up = below < 220 && above > below;
      setStyle(up
        ? { position: "fixed", left, width, bottom: vh - r.top + 4, maxHeight: Math.min(380, above) }
        : { position: "fixed", left, width, top: r.bottom + 4, maxHeight: Math.min(380, below) });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => { window.removeEventListener("resize", place); window.removeEventListener("scroll", place, true); };
  }, [open, anchor]);
  return style;
}

export default function PlaceField({
  label, value, onChange, error, help, required, placeholder = "Type a city, town or village", className,
  state, hideLabel, clearable = true, autoFocus, withMapResults,
}: {
  label: ReactNode;
  value: string | number | null | undefined;
  onChange: (id: string, place: Place | null) => void;
  error?: string;
  help?: ReactNode;
  required?: boolean;
  placeholder?: string;
  className?: string;
  /** limit suggestions (and browsing) to one state */
  state?: string;
  hideLabel?: boolean;
  clearable?: boolean;
  autoFocus?: boolean;
  /** also offer OpenStreetMap search results (map use: a location without a database id) */
  withMapResults?: boolean;
}) {
  const id = useId();
  const listId = `${id}-list`;
  const { meta } = useMeta();
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"search" | "browse">("search");
  const [items, setItems] = useState<Row[]>([]);
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const [browse, setBrowse] = useState<Browse>({});
  const [list, setList] = useState<{ names?: string[]; places?: Place[]; count?: number; loading?: boolean }>({});
  const seq = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLDivElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const dropStyle = useDropdownBox(field, open);

  // Show the chosen place's full name ("Dabhoi, Vadodara, Gujarat").
  useEffect(() => {
    if (!value) { if (!open) setText((t) => (items.some((p) => p.source === "map" && p.label === t) ? t : "")); return; }
    const major = meta?.cities.find((c) => String(c.id) === String(value));
    if (major) { setText(`${major.name}, ${major.state}`); return; }
    let live = true;
    fetchPlace(value).then((p) => { if (live && p) setText(p.label); });
    return () => { live = false; };
  }, [value, meta]); // eslint-disable-line react-hooks/exhaustive-deps

  // Close when clicking or tapping elsewhere.
  useEffect(() => {
    const onDoc = (e: Event) => {
      const t = e.target as Node;
      if (box.current?.contains(t) || pop.current?.contains(t)) return;
      setOpen(false);
    };
    document.addEventListener("pointerdown", onDoc);
    return () => document.removeEventListener("pointerdown", onDoc);
  }, []);

  // Browse: states -> districts -> every place in the district (paged).
  useEffect(() => {
    if (!open || mode !== "browse") return;
    let live = true;
    if (!browse.state) { setList({ names: meta?.states || [] }); return; }
    setList({ loading: true });
    if (!browse.district) {
      api<{ results: string[] }>("/geo/districts/", { params: { state: browse.state } })
        .then((r) => live && setList({ names: r.results })).catch(() => live && setList({ names: [] }));
    } else {
      api<{ results: Place[]; count: number }>("/geo/places/", { params: { state: browse.state, district: browse.district, limit: "100" } })
        .then((r) => live && setList({ places: r.results, count: r.count })).catch(() => live && setList({ places: [], count: 0 }));
    }
    return () => { live = false; };
  }, [open, mode, browse.state, browse.district, meta]);

  const moreInDistrict = async () => {
    if (!browse.state || !browse.district || !list.places) return;
    setList((l) => ({ ...l, loading: true }));
    try {
      const r = await api<{ results: Place[]; count: number }>("/geo/places/", {
        params: { state: browse.state, district: browse.district, limit: "100", offset: String(list.places.length) } });
      setList((l) => ({ places: [...(l.places || []), ...r.results], count: r.count }));
    } catch { setList((l) => ({ ...l, loading: false })); }
  };

  const search = (q: string) => {
    const n = ++seq.current;
    const needle = q.trim().toLowerCase();
    setMode("search");
    // Instant: the major cities shipped with the app.
    const local: Row[] = (meta?.cities || [])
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
      let rows: Row[] = local;
      try {
        const r = await api<{ results: Place[] }>("/geo/places/", { params: { q: q.trim(), state: state || "", limit: "15" } });
        if (n !== seq.current) return;
        r.results.forEach((p) => labelCache.set(String(p.id), p));
        const seen = new Set(local.map((p) => p.id));
        rows = [...local, ...r.results.filter((p) => !seen.has(p.id))].slice(0, 15);
        setItems(rows);
      } catch { /* keep the instant matches */ }
      // Not in the gazetteer? On the map, any OpenStreetMap place works as a starting point.
      if (withMapResults && needle.length >= 3 && rows.length < 5) {
        try {
          const g = await api<{ results: GeoResult[] }>("/geo/search/", { params: { q: q.trim() } });
          if (n !== seq.current) return;
          const known = new Set(rows.map((p) => p.name.toLowerCase()));
          const extra: Row[] = g.results.filter((x) => !known.has(x.name.toLowerCase())).slice(0, 5).map((x, k) => ({
            id: -(k + 1), name: x.name, district: "", state: "", kind: "locality", label: x.label, population: null,
            is_major: false, lat: x.lat, lng: x.lng, source: "map" }));
          setItems([...rows, ...extra]);
        } catch { /* map search is optional */ }
      }
      if (n === seq.current) setBusy(false);
    }, 180);
  };

  const pick = (p: Row) => {
    if (p.source !== "map") labelCache.set(String(p.id), p);
    setText(p.label);
    setOpen(false);
    onChange(p.source === "map" ? "" : String(p.id), p);
  };

  const startBrowse = () => {
    setMode("browse");
    setBrowse(state ? { state } : {});
    setOpen((o) => !(o && mode === "browse"));
  };

  const searchList = open && mode === "search" && (items.length > 0 || (text.trim().length >= 2 && !busy));
  const browseList = open && mode === "browse";

  return (
    <div className={className ?? "mb-3"} ref={box}>
      <label className={`form-label ${hideLabel ? "visually-hidden" : ""}`} htmlFor={id}>
        {label}{required && <span className="req" aria-hidden="true"> *</span>}
      </label>
      <div className={`place-field ${clearable ? "" : "no-clear"}`} ref={field}>
        <i className="bi bi-geo-alt place-field-icon" aria-hidden="true" />
        <input
          id={id}
          className={`form-control ${error ? "is-invalid" : ""}`}
          value={text}
          placeholder={placeholder}
          autoComplete="off"
          autoFocus={autoFocus}
          role="combobox"
          aria-expanded={searchList || browseList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-invalid={!!error}
          aria-required={required}
          onFocus={() => { if (text && !value) { setOpen(true); search(text); } }}
          onChange={(e) => { setText(e.target.value); setOpen(true); search(e.target.value); if (value) onChange("", null); }}
          onKeyDown={(e) => {
            if (!searchList || !items.length) return;
            if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, items.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
            else if (e.key === "Enter") { e.preventDefault(); pick(items[active]); }
            else if (e.key === "Escape") setOpen(false);
          }}
        />
        <div className="place-field-actions">
          {busy && <span className="spinner-border spinner-border-sm text-muted" aria-hidden="true" />}
          {clearable && (value || text) && !busy && (
            <button type="button" aria-label="Clear place" onClick={() => { setText(""); setItems([]); onChange("", null); }}>
              <i className="bi bi-x-lg" />
            </button>
          )}
          <button type="button" aria-label="Browse all places by state and district" aria-expanded={browseList} title="Browse all places" onClick={startBrowse}>
            <i className={`bi bi-chevron-${browseList ? "up" : "down"}`} />
          </button>
        </div>
      </div>
      {(searchList || browseList) && createPortal(
        <div className="place-pop" ref={pop} style={dropStyle}>
          {searchList && (
            <ul className="place-suggest" id={listId} role="listbox">
              {items.map((p, i) => (
                <li key={`${p.source || "db"}-${p.id}`} role="option" aria-selected={i === active}>
                  <button type="button" className={i === active ? "active" : ""} onMouseEnter={() => setActive(i)} onClick={() => pick(p)}>
                    <span className="fw-semibold">{p.name}</span>
                    <span className="text-muted small d-block text-truncate">
                      {p.source === "map" ? p.label : [p.district !== p.name ? p.district : "", p.state].filter(Boolean).join(", ")}
                    </span>
                    <span className="place-kind">{p.source === "map" ? "Map" : KIND_LABEL[p.kind] || ""}</span>
                  </button>
                </li>
              ))}
              {!items.length && (
                <li className="px-3 py-2 small text-muted">
                  No place found. Check the spelling, or <button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={startBrowse}>browse by state and district</button>.
                </li>
              )}
            </ul>
          )}
          {browseList && (
            <div className="place-browse" id={listId}>
              <div className="place-browse-head">
                {browse.state && (
                  <button type="button" aria-label="Back" onClick={() => setBrowse(browse.district ? { state: browse.state } : state ? { state } : {})}>
                    <i className="bi bi-arrow-left" />
                  </button>
                )}
                <span className="text-truncate">
                  {browse.district ? `${browse.district}, ${browse.state}` : browse.state ? `${browse.state}: choose a district` : "Choose a state"}
                </span>
                {list.count != null && <small className="text-muted ms-auto text-nowrap">{list.count.toLocaleString("en-IN")} places</small>}
              </div>
              <ul role="listbox" aria-label="Places">
                {list.names?.map((n) => (
                  <li key={n}><button type="button" onClick={() => setBrowse(browse.state ? { state: browse.state, district: n } : { state: n })}>
                    <span>{n}</span><i className="bi bi-chevron-right text-muted" />
                  </button></li>
                ))}
                {list.places?.map((p) => (
                  <li key={p.id}><button type="button" onClick={() => pick(p)}>
                    <span>{p.name}</span><span className="place-kind">{KIND_LABEL[p.kind]}</span>
                  </button></li>
                ))}
                {list.names && !list.names.length && <li className="px-3 py-2 small text-muted">Nothing listed here yet.</li>}
                {list.places && !list.places.length && !list.loading && <li className="px-3 py-2 small text-muted">No places listed for this district yet.</li>}
              </ul>
              {list.loading && <div className="px-3 py-2 small text-muted"><span className="spinner-border spinner-border-sm me-2" />Loading…</div>}
              {list.places && list.count != null && list.places.length < list.count && !list.loading && (
                <button type="button" className="btn btn-link btn-sm w-100" onClick={moreInDistrict}>
                  Show more ({(list.count - list.places.length).toLocaleString("en-IN")} left)
                </button>
              )}
            </div>
          )}
        </div>,
        document.body,
      )}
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
