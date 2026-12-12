import PlaceField from "../../components/PlaceField";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AMENITY_STYLE, ExploreMap, adminLevelsAt, savedMapView, type Amenity, type ContextAction, type MapPlaceLabel, type SearchArea, type VillageTiles } from "../../components/MapView";
import { fmtCoords } from "../../lib/measure";
import { describeSmartQuery, looksLikeSmartQuery, parseSmartQuery, smartQueryParams, type SmartQuery } from "../../lib/smartSearch";
import { addRecent, clearRecent, loadRecent, type RecentSearch } from "../../lib/recent";
import NavigationPanel, { type NavFix } from "../../components/NavigationPanel";
import SaveMenu from "../../components/SaveMenu";
import SuggestEdit from "../../components/SuggestEdit";
import { placeInfo, type PlaceInfo } from "../../lib/placeInfo";
import { addViewed } from "../../lib/recent";
import { useToast } from "../../components/toast";
import { ErrorState, LogoBox, Stars } from "../../components/ui";
import { api, mediaUrl } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useApi, useDocumentTitle, useQueryState } from "../../lib/hooks";
import {
  directionsUrl, distanceKm, fmtDuration, fmtKm, locateMe,
  type GeoResult, type LatLng, type MapCompany, type MapPlace, type MapStyleKey, type Route, type Selection, type TravelMode,
} from "../../lib/maps";
import { useMeta } from "../../lib/meta";

const WORK_MODE: Record<string, string> = { onsite: "On-site", remote: "Remote", hybrid: "Hybrid" };
// OSRM profiles (open-source routing on OpenStreetMap roads). "Drive" also suits two-wheelers.
const TRAVEL: { mode: TravelMode; icon: string; label: string }[] = [
  { mode: "car", icon: "car-front", label: "Drive" },
  { mode: "bike", icon: "bicycle", label: "Cycle" },
  { mode: "foot", icon: "person-walking", label: "Walk" },
];
const PLACES_MIN_ZOOM = 11;

type Origin = { label: string; at: LatLng };
const fromText = (o: Origin) => (o.label === "you" ? "from you" : `from ${o.label}`);
/** Distance from the origin to the company's nearest office (HQ or branch): PostGIS's figure from the
 * server when the list was fetched for this origin, else computed locally. */
const companyKm = (o: LatLng, c: MapCompany) => c.distance_km ?? Math.min(distanceKm(o, c.location), ...c.branches.map((b) => distanceKm(o, b.location)));
/** ~100 m precision is plenty for "near me" and keeps the exact position off server logs. */
const coarse = (p: LatLng) => `${p.lat.toFixed(3)},${p.lng.toFixed(3)}`;
// Distance slider stops (km); position 0 on the slider means "any distance".
const RADII = [1, 2, 5, 10, 15, 25, 50, 100];

type Target = { name: string; address?: string; city_name?: string | null; location: MapCompany["location"] };

// ------------------------------------------------------------------ small pieces

/** "Within N km" slider over RADII; the far left is "Any distance". Applies once the thumb rests. */
function RadiusSlider({ km, onChange }: { km: number; onChange: (km: number) => void }) {
  const [pos, setPos] = useState(km ? RADII.indexOf(km) + 1 : 0);
  useEffect(() => { setPos(km ? RADII.indexOf(km) + 1 : 0); }, [km]);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const shown = pos ? RADII[pos - 1] : 0;
  return (
    <label className="map-radius d-flex align-items-center gap-2 flex-grow-1 mb-0 small">
      <span className="text-nowrap" style={{ minWidth: "7.5em" }} aria-hidden="true">{shown ? `Within ${shown} km` : "Any distance"}</span>
      <input type="range" className="form-range flex-grow-1" min={0} max={RADII.length} step={1} value={pos} aria-label="Distance"
        aria-valuetext={shown ? `Within ${shown} km` : "Any distance"}
        onChange={(e) => {
          const p = Number(e.target.value);
          setPos(p);
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => onChange(p ? RADII[p - 1] : 0), 350);
        }} />
    </label>
  );
}

function Rating({ c }: { c: MapCompany }) {
  if (!c.review_count || c.average_rating == null) return <span className="small text-muted">No reviews yet</span>;
  return (
    <span className="small d-inline-flex align-items-center gap-1 flex-wrap">
      <Stars value={c.average_rating} /><b>{c.average_rating.toFixed(1)}</b>
      <span className="text-muted">({c.review_count} review{c.review_count > 1 ? "s" : ""})</span>
    </span>
  );
}

function useGeoSearch(q: string, near: LatLng | null) {
  const [results, setResults] = useState<GeoResult[]>([]);
  useEffect(() => {
    if (q.trim().length < 3) { setResults([]); return; }
    let live = true;
    const t = setTimeout(async () => {
      try {
        const r = await api<{ results: GeoResult[] }>("/geo/search/", { params: { q, ...(near ? { near: `${near.lat},${near.lng}` } : {}) } });
        if (live) setResults(r.results);
      } catch { if (live) setResults([]); }
    }, 450);
    return () => { live = false; clearTimeout(t); };
  }, [q, near]);
  return results;
}

type LayerState = { heatmap: boolean; heatOpacity: number; terrain: boolean; terrainShade: number };

/** Weather and air quality at a spot (Open-Meteo), shown only when the server has it switched on. */
function WeatherCard({ at }: { at: LatLng }) {
  const key = `${at.lat.toFixed(2)},${at.lng.toFixed(2)}`;
  const [w, setW] = useState<any>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    setW(null); setFailed(false);
    api<{ enabled: boolean; result?: any }>("/geo/weather/", { params: { at: key } })
      .then((r) => { if (live) setW(r.enabled ? r.result : false); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [key]);
  if (w === false) return null;
  if (failed) return <div className="map-weather small text-muted"><i className="bi bi-cloud-slash me-1" />Weather is unavailable right now.</div>;
  if (!w) return null;
  const t = w.time ? new Date(`${w.time}+05:30`).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }) : "";
  return (
    <div className="map-weather" aria-label="Weather here">
      <div className="d-flex align-items-center gap-2">
        <i className="bi bi-cloud-sun fs-4 text-warning" aria-hidden="true" />
        <div className="flex-grow-1">
          <b>{Math.round(w.temperature_c)}°C</b> <span className="text-muted">{w.summary}</span>
          <div className="small text-muted">Feels {Math.round(w.feels_like_c)}°C · humidity {w.humidity}% · wind {Math.round(w.wind_kmh)} km/h{w.precipitation_mm ? ` · rain ${w.precipitation_mm} mm` : ""}</div>
        </div>
      </div>
      {w.air && <div className="small mt-1"><i className="bi bi-wind me-1" />Air quality: <b>{w.air.us_aqi}</b> ({w.air.label}){w.air.pm2_5 != null ? ` · PM2.5 ${w.air.pm2_5}` : ""}</div>}
      <div className="small text-muted mt-1">Open-Meteo{t ? ` · at ${t}` : ""}</div>
    </div>
  );
}

const UNAVAILABLE_LAYERS: [string, string, string][] = [
  ["stoplights", "Live traffic", "No traffic data provider is set up. Route times are typical, not live."],
  ["bus-front", "Public transport", "No timetable (GTFS) data for India is set up yet. Stations show under Nearby."],
  ["bicycle", "Cycling routes", "No cycling map source is set up. Bike directions still work."],
];

function LayersPanel({ layers, setLayers, onClose, border, admin }: { layers: LayerState; setLayers: (l: LayerState) => void; onClose: () => void;
  border: { name: string; on: boolean; set: (on: boolean) => void; source?: string; approx?: boolean } | null;
  admin: { on: boolean; set: (on: boolean) => void } }) {
  const set = (patch: Partial<LayerState>) => setLayers({ ...layers, ...patch });
  return (
    <div className="map-layers-panel" role="dialog" aria-label="Map layers">
      <div className="d-flex align-items-center mb-2">
        <b className="flex-grow-1">Map layers</b>
        <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={onClose} aria-label="Close layers"><i className="bi bi-x-lg" /></button>
      </div>
      <div className="map-layer-item">
        <div className="form-check form-switch mb-0">
          <input className="form-check-input" type="checkbox" role="switch" id="lyr-admin" checked={admin.on} onChange={(e) => admin.set(e.target.checked)} />
          <label className="form-check-label fw-semibold" htmlFor="lyr-admin">States, districts &amp; talukas</label>
        </div>
        <div className="small text-muted">Borders and names; tap an area to see its companies and openings. More detail as you zoom in: states, then districts, talukas, city limits and wards where they're mapped. Villages from zoom 11 where the Survey of India has published them.
          States, districts, sub-districts and villages: official borders, © Survey of India. City limits and wards: OpenStreetMap, Gujarat first.</div>
      </div>
      {border && (
        <div className="map-layer-item">
          <div className="form-check form-switch mb-0">
            <input className="form-check-input" type="checkbox" role="switch" id="lyr-border" checked={border.on} onChange={(e) => border.set(e.target.checked)} />
            <label className="form-check-label fw-semibold" htmlFor="lyr-border">Area border</label>
          </div>
          <div className="small text-muted">
            {border.approx ? `An approximate area around ${border.name}: OpenStreetMap has no border for it.`
              : <>The red dotted outline of {border.name}. Source: {border.source
                ? <a href="https://github.com/datameet/Municipal_Spatial_Data" target="_blank" rel="noopener noreferrer">{border.source}</a>
                : "OpenStreetMap"}.</>}
          </div>
        </div>
      )}
      <div className="map-layer-item">
        <div className="form-check form-switch mb-0">
          <input className="form-check-input" type="checkbox" role="switch" id="lyr-heat" checked={layers.heatmap} onChange={(e) => set({ heatmap: e.target.checked })} />
          <label className="form-check-label fw-semibold" htmlFor="lyr-heat">Opportunity heatmap</label>
        </div>
        <div className="small text-muted">Where open internships and jobs are, weighted by how many are open.</div>
        <div className="map-heat-legend" aria-hidden="true"><span>Fewer</span><i /><span>More</span></div>
        {layers.heatmap && (
          <label className="small d-flex align-items-center gap-2 mt-1">Opacity
            <input type="range" className="form-range" min={0.2} max={1} step={0.05} value={layers.heatOpacity} onChange={(e) => set({ heatOpacity: Number(e.target.value) })} aria-label="Heatmap opacity" />
          </label>
        )}
      </div>
      <div className="map-layer-item">
        <div className="form-check form-switch mb-0">
          <input className="form-check-input" type="checkbox" role="switch" id="lyr-terrain" checked={layers.terrain} onChange={(e) => set({ terrain: e.target.checked })} />
          <label className="form-check-label fw-semibold" htmlFor="lyr-terrain">Terrain</label>
        </div>
        <div className="small text-muted">Hills and valleys. Turn on 3D to see the relief. Elevation: Mapzen terrain tiles (AWS Open Data).</div>
        {layers.terrain && (
          <label className="small d-flex align-items-center gap-2 mt-1">Shading
            <input type="range" className="form-range" min={0.1} max={1} step={0.05} value={layers.terrainShade} onChange={(e) => set({ terrainShade: Number(e.target.value) })} aria-label="Terrain shading" />
          </label>
        )}
      </div>
      <div className="map-layer-item">
        <div className="fw-semibold">Nearby places</div>
        <div className="small text-muted mb-1">Turn these on with the Nearby buttons in the side panel. From OpenStreetMap.</div>
        <div className="d-flex flex-wrap gap-2 small">
          {Object.values(AMENITY_STYLE).map((st) => <span key={st.label}><i className="map-legend-dot" style={{ background: st.color }} />{st.label}</span>)}
        </div>
      </div>
      <div className="small text-muted fw-semibold mt-2 mb-1">Not available yet</div>
      {UNAVAILABLE_LAYERS.map(([icon, name, why]) => (
        <div key={name} className="map-layer-item is-off"><i className={`bi bi-${icon} me-1`} /><b>{name}</b><div className="small text-muted">{why}</div></div>
      ))}
    </div>
  );
}

type AreaBrief = { id: number; name: string; level: string; level_label: string };
type AreaDetail = AreaBrief & {
  name_local: string; parent: AreaBrief | null; state: AreaBrief | null; district: AreaBrief | null; area_km2: number | null;
  bbox: [number, number, number, number]; children: AreaBrief[]; coverage: Record<string, boolean>;
  companies: number; internships: number; jobs: number; source: string; license: string; verification: string;
  dataset_version: string; geometry: any;
};
const COVERAGE_LABEL: Record<string, string> = { subdistrict: "Taluka / tehsil", municipality: "City / municipal", ward: "Ward" };

/** A clicked state, district, taluka, city limit or ward: facts from the database only. */
/** A searched or tapped city / town / village / state, laid out like Google Maps' place card. */
function SearchedPlacePanel({ p, kind, local, onClose, onRoute }: { p: MapPlace; kind: string; local: string; onClose: () => void; onRoute: () => void }) {
  const info = usePlaceInfo(p.name, p.location, kind);
  const sub = info?.description ? info.description.replace(/^./, (x) => x.toUpperCase()) : p.address || p.city_name;
  return (
    <div className="map-detail place-panel">
      <PlaceHero info={info} />
      <div className="d-flex align-items-start gap-2">
        <div className="min-w-0 flex-grow-1">
          <h2 className="h4 mb-0">{p.name}</h2>
          {local && <div className="text-muted">{local}</div>}
          {sub && <div className="small text-muted">{sub}</div>}
        </div>
        <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close"><i className="bi bi-x-lg" /></button>
      </div>
      <ActionBar target={p} onRoute={onRoute} />
      <WeatherCard at={p.location} />
      <QuickFacts info={info} />
      <p className="small text-muted mb-0">Move or zoom the map to see verified companies and other offices around here.</p>
    </div>
  );
}

function AreaPanel({ a, onClose, onPick, onShow, showing }: {
  a: AreaDetail; onClose: () => void; onPick: (id: number) => void; onShow: () => void; showing: boolean;
}) {
  const within = [a.district && a.district.id !== a.id ? a.district : null, a.state && a.state.id !== a.id ? a.state : null].filter(Boolean) as AreaBrief[];
  const kids = a.children.slice(0, 60);
  const missing = Object.entries(a.coverage).filter(([, ok]) => !ok).map(([lvl]) => COVERAGE_LABEL[lvl] || lvl);
  const center = { lat: (a.bbox[1] + a.bbox[3]) / 2, lng: (a.bbox[0] + a.bbox[2]) / 2 };
  const info = usePlaceInfo(a.name, center, a.level === "state" ? "state" : a.level === "district" ? "district" : a.level === "municipality" ? "city" : "");
  return (
    <div className="map-detail area-panel">
      <PlaceHero info={info} />
      <div className="d-flex align-items-start gap-2">
        <div className="min-w-0 flex-grow-1">
          <span className="badge area-badge mb-1">{a.level_label}</span>
          <h2 className="h5 mb-1">{a.name}</h2>
          {a.name_local && <div className="small text-muted">{a.name_local}</div>}
          {within.length > 0 && (
            <div className="small text-muted">in {within.map((w, i) => (
              <span key={w.id}>{i > 0 && ", "}<button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={() => onPick(w.id)}>{w.name}</button></span>))}
            </div>
          )}
        </div>
        <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Remove the selected area"><i className="bi bi-x-lg" /></button>
      </div>
      <div className="area-stats my-2">
        <div><b>{a.companies}</b><span>companies</span></div>
        <div><b>{a.internships}</b><span>internships</span></div>
        <div><b>{a.jobs}</b><span>jobs</span></div>
        {a.area_km2 != null && <div><b>{a.area_km2 >= 100 ? Math.round(a.area_km2).toLocaleString("en-IN") : a.area_km2.toFixed(1)}</b><span>km²</span></div>}
      </div>
      <div className="d-flex flex-wrap gap-2 mb-2">
        <button type="button" className={`btn btn-sm ${showing ? "btn-primary" : "btn-accent"}`} onClick={onShow} aria-pressed={showing}>
          <i className="bi bi-funnel me-1" />{showing ? "Showing companies here" : "Show companies here"}</button>
        <Link className="btn btn-sm btn-outline-primary" to={`/internships?area=${a.id}`}>Internships here</Link>
        <Link className="btn btn-sm btn-outline-primary" to={`/jobs?area=${a.id}`}>Jobs here</Link>
      </div>
      <QuickFacts info={info} />
      {kids.length > 0 && (
        <>
          <div className="small fw-semibold mb-1">{kids.length === a.children.length ? a.children.length : `${kids.length} of ${a.children.length}`} areas inside</div>
          <div className="area-children mb-2">
            {kids.map((k) => <button key={k.id} type="button" className="btn btn-sm btn-ghost" onClick={() => onPick(k.id)} title={k.level_label}>{k.name}</button>)}
          </div>
        </>
      )}
      {missing.length > 0 && (
        <div className="small text-muted mb-1"><i className="bi bi-info-circle me-1" />Not available yet for this area: {missing.join(", ").toLowerCase()} borders.</div>
      )}
      <div className="small text-muted">Border: {a.source} ({a.license}){a.verification === "community" ? ", community-mapped" : ", from municipal ward maps"} · data {a.dataset_version}</div>
    </div>
  );
}

function MapControls({ styleKey, setStyleKey, tilt, setTilt, onReset, streetView, setStreetView, layersOpen, setLayersOpen, layersOn, measuring, setMeasuring }: {
  styleKey: MapStyleKey; setStyleKey: (s: MapStyleKey) => void; tilt: boolean; setTilt: (b: boolean) => void; onReset: () => void;
  streetView: boolean; setStreetView: (b: boolean) => void; layersOpen: boolean; setLayersOpen: (b: boolean) => void; layersOn: boolean;
  measuring: boolean; setMeasuring: (b: boolean) => void;
}) {
  const opts: { key: MapStyleKey; label: string; icon: string }[] = [
    { key: "streets", label: "Standard", icon: "map" },
    { key: "light", label: "Light", icon: "brightness-high" },
    { key: "dark", label: "Dark", icon: "moon-stars" },
    { key: "satellite", label: "Satellite", icon: "globe-asia-australia" },
  ];
  return (
    <div className="map-layer-switch" role="group" aria-label="Map type">
      {opts.map((o) => (
        <button key={o.key} type="button" className={styleKey === o.key ? "active" : ""} aria-pressed={styleKey === o.key} onClick={() => setStyleKey(o.key)}>
          <i className={`bi bi-${o.icon}`} /><span>{o.label}</span>
        </button>
      ))}
      <button type="button" className={tilt ? "active" : ""} aria-pressed={tilt} onClick={() => setTilt(!tilt)} title="Tilt the map to see 3D buildings">
        <i className="bi bi-badge-3d" /><span>3D</span>
      </button>
      <button type="button" className={layersOpen || layersOn ? "active" : ""} aria-expanded={layersOpen} onClick={() => setLayersOpen(!layersOpen)}
        title="Layers: heatmap, terrain and more">
        <i className="bi bi-layers" /><span>Layers</span>
      </button>
      <button type="button" className={measuring ? "active" : ""} aria-pressed={measuring} onClick={() => setMeasuring(!measuring)}
        title="Measure distance or area: tap points on the map">
        <i className="bi bi-rulers" /><span>Measure</span>
      </button>
      <button type="button" className={streetView ? "active" : ""} aria-pressed={streetView} onClick={() => setStreetView(!streetView)}
        title="Street view: tap a street on the map to see photos of it">
        <i className="bi bi-person-walking" /><span>Street</span>
      </button>
      <button type="button" onClick={onReset} title="Reset the map view (north up, fit results)">
        <i className="bi bi-arrows-angle-contract" /><span>Reset</span>
      </button>
    </div>
  );
}

// ------------------------------------------------------------------ rows

function CompanyRow({ c, origin, onClick }: { c: MapCompany; origin: Origin | null; onClick: () => void }) {
  return (
    <button type="button" className="map-row" onClick={onClick}>
      <LogoBox src={c.logo} name={c.name} />
      <span className="min-w-0 flex-grow-1 text-start">
        <span className="d-block fw-semibold text-truncate">{c.name} <i className="bi bi-patch-check-fill text-warning small" /></span>
        <span className="d-block small text-muted text-truncate">
          {[c.industry_name, c.city_name?.split(",")[0]].filter(Boolean).join(" · ")}{origin && <> · {fmtKm(companyKm(origin.at, c))}</>}
        </span>
        <Rating c={c} />
      </span>
      <span className="d-flex flex-column gap-1 align-items-end">
        <span className={`map-row-count ${c.internships_count ? "" : "zero"}`} title="Open internships"><b>{c.internships_count}</b><small>intern</small></span>
        {c.jobs_count > 0 && <span className="map-row-count job" title="Open jobs"><b>{c.jobs_count}</b><small>jobs</small></span>}
      </span>
    </button>
  );
}

function PlaceRow({ p, origin, onClick }: { p: MapPlace; origin: Origin | null; onClick: () => void }) {
  return (
    <button type="button" className="map-row is-place" onClick={onClick}>
      <span className="map-row-icon"><i className="bi bi-building" /></span>
      <span className="min-w-0 flex-grow-1 text-start">
        <span className="d-block fw-semibold text-truncate">{p.name}</span>
        <span className="d-block small text-muted text-truncate">
          {[p.category, p.address || p.city_name?.split(",")[0]].filter(Boolean).join(" · ")}{origin && <> · {fmtKm(distanceKm(origin.at, p.location))}</>}
        </span>
      </span>
    </button>
  );
}

// ------------------------------------------------------------------ panels

/** Photo and quick facts about a place, from Wikipedia (like Google Maps' place card). */
function usePlaceInfo(name: string, at: LatLng | null, kind = "") {
  const [info, setInfo] = useState<PlaceInfo | null | undefined>(undefined);
  const key = at ? `${name}|${at.lat.toFixed(3)},${at.lng.toFixed(3)}` : "";
  useEffect(() => {
    if (!at || !name) { setInfo(null); return; }
    let live = true;
    setInfo(undefined);
    placeInfo(name, at, kind).then((i) => { if (live) setInfo(i); });
    return () => { live = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return info;
}

function PlaceHero({ info }: { info: PlaceInfo | null | undefined }) {
  if (info === undefined) return <div className="place-hero skeleton" aria-hidden="true" />;
  if (!info?.image) return null;
  return <a className="place-hero" href={info.url} target="_blank" rel="noopener noreferrer" style={{ backgroundImage: `url("${info.image}")` }}
    aria-label={`Photo of ${info.title} on Wikipedia`} />;
}

function QuickFacts({ info }: { info: PlaceInfo | null | undefined }) {
  if (info === undefined) return <div className="place-facts"><div className="ph-skel"><i /><i /><i /></div></div>;
  if (!info) return null;
  return (
    <div className="place-facts">
      <h3 className="h6 mb-1">Quick facts</h3>
      <p className="small mb-1 clamp-3">{info.extract} <a href={info.url} target="_blank" rel="noopener noreferrer">More</a></p>
      <div className="small text-muted">From Wikipedia (CC BY-SA)</div>
    </div>
  );
}

function ActionBar({ target, onRoute, share }: { target: Target; onRoute: () => void; share?: string }) {
  const toast = useToast();
  const doShare = async () => {
    const url = share ? new URL(share, window.location.origin).toString() : window.location.href;
    try {
      if (navigator.share) await navigator.share({ title: target.name, url });
      else { await navigator.clipboard.writeText(url); toast("Link copied"); }
    } catch { /* share sheet dismissed */ }
  };
  return (
    <div className="map-actions">
      <button type="button" className="map-action primary" onClick={onRoute}><i className="bi bi-sign-turn-right-fill" /><span>Directions</span></button>
      <a className="map-action" href={directionsUrl(target)} target="_blank" rel="noopener noreferrer"><i className="bi bi-box-arrow-up-right" /><span>Open in maps</span></a>
      <button type="button" className="map-action" onClick={doShare}><i className="bi bi-share" /><span>Share</span></button>
    </div>
  );
}

function CompanyPanel({ c, origin, onClose, onRoute }: { c: MapCompany; origin: Origin | null; onClose: () => void; onRoute: () => void }) {
  useEffect(() => { addViewed({ name: c.name, label: c.city_name || "", lat: c.location.lat, lng: c.location.lng, type: "company", slug: c.slug }); }, [c.slug]); // eslint-disable-line react-hooks/exhaustive-deps
  const [tab, setTab] = useState<"internship" | "job">(c.internships_count || !c.jobs_count ? "internship" : "job");
  const rows = c.internships.filter((i) => i.kind === tab);
  const total = tab === "job" ? c.jobs_count : c.internships_count;
  return (
    <div className="map-detail">
      <div className="d-flex gap-3 align-items-start">
        <LogoBox src={c.logo} name={c.name} size="lg" />
        <div className="min-w-0 flex-grow-1">
          <h2 className="h5 mb-1">{c.name} <i className="bi bi-patch-check-fill text-warning" title="Verified company" /></h2>
          <Rating c={c} />
          <div className="small text-muted mt-1">{[c.industry_name, c.city_name].filter(Boolean).join(" · ")}</div>
        </div>
        <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close"><i className="bi bi-x-lg" /></button>
      </div>
      <ActionBar target={c} onRoute={onRoute} share={`/map?company=${c.slug}`} />
      {c.location.precise && <WeatherCard at={c.location} />}
      <div className="mb-3"><SaveMenu target={{ kind: "company", company: c.slug, label: c.name }} /></div>
      {c.photos.length > 0 && (
        <div className="map-photos" aria-label="Photos">{c.photos.map((u, i) => <img key={i} src={mediaUrl(u)} alt="" loading="lazy" />)}</div>
      )}
      {c.tagline && <p className="small mb-2">{c.tagline}</p>}
      <div className="small d-grid gap-1">
        <div><i className="bi bi-geo-alt me-2 text-muted" />{c.address || c.city_name}{!c.location.precise && <span className="text-muted"> (approximate – city centre)</span>}</div>
        {origin && <div><i className="bi bi-signpost-split me-2 text-muted" />{fmtKm(companyKm(origin.at, c))} {fromText(origin)} (straight line)</div>}
      </div>
      {c.branches.length > 0 && (
        <div className="small mt-2"><i className="bi bi-buildings me-2 text-muted" />{c.branches.length + 1} offices: {c.branches.map((b) => b.name).join(", ")}</div>
      )}
      <div className="kind-switch mt-4 mb-2 w-100" role="tablist">
        <button type="button" role="tab" className={`flex-fill ${tab === "internship" ? "active" : ""}`} aria-selected={tab === "internship"} onClick={() => setTab("internship")}>Internships ({c.internships_count})</button>
        <button type="button" role="tab" className={`flex-fill ${tab === "job" ? "active" : ""}`} aria-selected={tab === "job"} onClick={() => setTab("job")}>Jobs ({c.jobs_count})</button>
      </div>
      {rows.length ? (
        <div className="d-grid gap-2">
          {rows.map((i) => (
            <Link key={i.id} to={`/internships/${i.id}/${i.slug}`} className="map-intern">
              <span className="fw-semibold d-block">{i.title}</span>
              <span className="small text-muted d-block">{i.category} · {WORK_MODE[i.work_mode] || i.work_mode} · {i.type_label}{i.branch_name && <> · {i.branch_name}</>}</span>
              <span className="stipend small">{i.pay}</span>
            </Link>
          ))}
          {total > rows.length && <Link className="small fw-semibold" to={`/companies/${c.slug}`}>See all {total} <i className="bi bi-arrow-right" /></Link>}
        </div>
      ) : <p className="small text-muted">{tab === "job" ? "No open jobs right now." : "No open internships right now."}</p>}
      <Link className="btn btn-outline-primary w-100 mt-3" to={`/companies/${c.slug}`}>
        <i className="bi bi-building me-1" />Full profile, all internships &amp; reviews
      </Link>
      <div className="mt-3"><SuggestEdit about={{ company: c.slug, name: c.name }} /></div>
    </div>
  );
}

function PlacePanel({ base, origin, onClose, onRoute }: { base: MapPlace; origin: Origin | null; onClose: () => void; onRoute: () => void }) {
  const { user } = useAuth();
  const toast = useToast();
  const { data, reload } = useApi<MapPlace>(`/places/${base.id}/`);
  const p = { ...base, ...(data || {}) };
  const [claiming, setClaiming] = useState(false);
  const [msg, setMsg] = useState("");
  return (
    <div className="map-detail">
      <div className="d-flex gap-3 align-items-start">
        <span className="map-row-icon lg"><i className="bi bi-building" /></span>
        <div className="min-w-0 flex-grow-1">
          <h2 className="h5 mb-1">{p.name}</h2>
          <span className="badge text-bg-light border">Not on InternConnect yet</span>
          <div className="small text-muted mt-1">{[p.category, p.city_name].filter(Boolean).join(" · ")}</div>
        </div>
        <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close"><i className="bi bi-x-lg" /></button>
      </div>
      <ActionBar target={p} onRoute={onRoute} />
      <WeatherCard at={p.location} />
      <div className="mb-3"><SaveMenu target={{ kind: "place", label: p.name, lat: p.location.lat, lng: p.location.lng }} /></div>
      {/^[0-9a-f-]{36}$/.test(p.id) && <div className="mb-3"><SuggestEdit about={{ place: p.id, name: p.name }} /></div>}
      <div className="small d-grid gap-1">
        <div><i className="bi bi-geo-alt me-2 text-muted" />{p.address || p.city_name || "Address not listed"}</div>
        {origin && <div><i className="bi bi-signpost-split me-2 text-muted" />{fmtKm(distanceKm(origin.at, p.location))} {fromText(origin)} (straight line)</div>}
        {p.website && <div><i className="bi bi-globe me-2 text-muted" /><a href={p.website} target="_blank" rel="noopener noreferrer nofollow">{p.website.replace(/^https?:\/\//, "")}</a></div>}
      </div>
      <div className="map-note mt-3">
        <i className="bi bi-info-circle" />
        <span>This office comes from public OpenStreetMap data. Internships, ratings and reviews appear once the company joins InternConnect and is verified.</span>
      </div>
      {user?.role === "company" ? (
        p.my_claim ? (
          <div className="alert alert-info small mt-3 mb-0">Your claim: <b>{p.my_claim.status_label}</b>{p.my_claim.notes && <> – {p.my_claim.notes}</>}</div>
        ) : claiming ? (
          <form className="mt-3" onSubmit={async (e) => {
            e.preventDefault();
            try { const r = await api<{ detail: string }>(`/places/${p.id}/claim/`, { body: { message: msg } }); toast(r.detail); setClaiming(false); reload(); }
            catch (err: any) { toast(err.message, "danger"); }
          }}>
            <label className="form-label small" htmlFor="claim-msg">How are you connected to this office?</label>
            <textarea id="claim-msg" className="form-control mb-2" rows={3} maxLength={1000} value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="e.g. I'm the HR lead at this office." />
            <div className="d-flex gap-2"><button className="btn btn-primary btn-sm">Send claim</button><button type="button" className="btn btn-ghost btn-sm" onClick={() => setClaiming(false)}>Cancel</button></div>
          </form>
        ) : (
          <button type="button" className="btn btn-accent w-100 mt-3" onClick={() => setClaiming(true)}><i className="bi bi-patch-check me-1" />This is my company – claim it</button>
        )
      ) : !user ? (
        <Link className="btn btn-accent w-100 mt-3" to="/signup?role=company"><i className="bi bi-building-add me-1" />Is this your company? List it free</Link>
      ) : null}
    </div>
  );
}

function stepIcon(type: string, mod: string) {
  if (type === "depart") return "record-circle";
  if (type === "arrive") return "geo-alt-fill";
  if (type.includes("roundabout") || type === "rotary") return "arrow-repeat";
  if (mod.includes("uturn")) return "arrow-return-left";
  if (mod.includes("left")) return "arrow-up-left";
  if (mod.includes("right")) return "arrow-up-right";
  return "arrow-up";
}

function RoutePanel({ target, me, setMe, onClose, onRoute, onFix, start, onShareState }: {
  target: Target; me: LatLng | null; setMe: (p: LatLng) => void; onClose: () => void; onRoute: (r: Route | null) => void;
  onFix: (f: NavFix | null) => void;
  /** from a shared route link */
  start?: { origin: { label: string; at: LatLng } | null; mode: TravelMode };
  /** keep the URL in sync so the route can be shared */
  onShareState: (origin: LatLng | null, mode: TravelMode) => void;
}) {
  const toast = useToast();
  const { user } = useAuth();
  const [mode, setMode] = useState<TravelMode>(start?.mode || "car");
  const [pick, setPick] = useState(0);
  const [navigating, setNavigating] = useState(false);
  const [origin, setOrigin] = useState<{ label: string; at: LatLng } | null>(start?.origin || (me ? { label: "Your location", at: me } : null));
  useEffect(() => { onShareState(origin?.at || null, mode); }, [origin, mode]); // eslint-disable-line react-hooks/exhaustive-deps
  const [q, setQ] = useState("");
  const results = useGeoSearch(q, me);
  const [route, setRoute] = useState<Route | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // Up to 3 stops on the way (OSRM gives one route, no alternatives, when there are stops).
  const [stops, setStops] = useState<{ label: string; at: LatLng }[]>([]);
  const [addingStop, setAddingStop] = useState(false);
  const [stopQ, setStopQ] = useState("");
  const stopResults = useGeoSearch(addingStop ? stopQ : "", me);
  const via = stops.map((s) => `${s.at.lat},${s.at.lng}`).join(";");
  // Companies hiring along the chosen route.
  const [along, setAlong] = useState<{ km: number; results: any[] } | null>(null);
  const [alongBusy, setAlongBusy] = useState(false);

  useEffect(() => {
    if (!origin) return;
    let live = true;
    setBusy(true);
    setErr("");
    setAlong(null);
    api<Route>("/geo/route/", { params: { from: `${origin.at.lat},${origin.at.lng}`, to: `${target.location.lat},${target.location.lng}`, mode, ...(via ? { via } : {}) } })
      .then((r) => { if (live) { setRoute(r); setPick(0); onRoute(r); } })
      .catch((e) => { if (live) { setRoute(null); onRoute(null); setErr(e.message); } })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [origin, mode, target, via]);
  const findAlong = async (km: number) => {
    if (!chosen) return;
    setAlongBusy(true);
    try {
      const r = await api<{ within_km: number; results: any[] }>("/geo/along-route/", { body: { coordinates: chosen.geometry.coordinates, within_km: km } });
      setAlong({ km: r.within_km, results: r.results });
    } catch (e: any) { toast(e.message, "danger"); }
    finally { setAlongBusy(false); }
  };
  useEffect(() => () => onRoute(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  // The best route and its alternatives; the chosen one is drawn on top, the others faded.
  const options = route ? [route, ...(route.alternatives || [])] : [];
  const chosen = options[pick] || null;
  const choose = (i: number) => {
    setPick(i);
    if (route) onRoute({ ...options[i], alternatives: options.filter((_, j) => j !== i) });
  };

  const useMyLocation = async () => {
    try { const p = await locateMe(); setMe(p); setOrigin({ label: "Your location", at: p }); }
    catch (e: any) { toast(e.message, "danger"); }
  };

  if (navigating && chosen) {
    return (
      <div className="map-detail">
        <NavigationPanel route={chosen} mode={mode} target={target} icon={stepIcon}
          onRoute={(r) => onRoute(r)} onFix={onFix} onExit={() => { setNavigating(false); choose(pick); }} />
      </div>
    );
  }

  return (
    <div className="map-detail">
      <div className="d-flex align-items-start gap-2">
        <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Back"><i className="bi bi-arrow-left" /></button>
        <div className="min-w-0 flex-grow-1">
          <div className="small text-muted">Directions to</div>
          <h2 className="h6 mb-0 text-truncate">{target.name}</h2>
        </div>
      </div>

      <div className="route-from mt-3">
        <i className="bi bi-circle text-primary" />
        {origin ? (
          <button type="button" className="route-from-value" onClick={() => setOrigin(null)} title="Change starting point">{origin.label}<i className="bi bi-pencil ms-2 small text-muted" /></button>
        ) : (
          <div className="flex-grow-1 position-relative">
            <input className="form-control form-control-sm" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Choose starting point" aria-label="Starting point" />
            <div className="route-suggest">
              <button type="button" onClick={useMyLocation}><i className="bi bi-crosshair text-primary" /> Your location</button>
              {results.map((r, i) => (
                <button type="button" key={i} onClick={() => { setOrigin({ label: r.name, at: { lat: r.lat, lng: r.lng } }); setQ(""); }}>
                  <i className="bi bi-geo-alt" /> <span><b>{r.name}</b>{r.label && <small className="d-block text-muted">{r.label}</small>}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
      {stops.map((st, i) => (
        <div className="route-from" key={i}>
          <i className="bi bi-dot text-primary fs-4" aria-hidden="true" />
          <span className="route-from-value static text-truncate flex-grow-1">Stop {i + 1}: {st.label}</span>
          <button type="button" className="btn btn-ghost btn-sm" aria-label={`Remove stop ${st.label}`} onClick={() => setStops(stops.filter((_, j) => j !== i))}><i className="bi bi-x-lg" /></button>
        </div>
      ))}
      {addingStop ? (
        <div className="route-from">
          <i className="bi bi-plus-circle text-primary" />
          <div className="flex-grow-1 position-relative">
            <input className="form-control form-control-sm" autoFocus value={stopQ} onChange={(e) => setStopQ(e.target.value)} placeholder="Add a stop on the way" aria-label="Stop" />
            <div className="route-suggest">
              {stopResults.map((r, i) => (
                <button type="button" key={i} onClick={() => { setStops([...stops, { label: r.name, at: { lat: r.lat, lng: r.lng } }]); setStopQ(""); setAddingStop(false); }}>
                  <i className="bi bi-geo-alt" /> <span><b>{r.name}</b>{r.label && <small className="d-block text-muted">{r.label}</small>}</span>
                </button>
              ))}
            </div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setAddingStop(false); setStopQ(""); }}>Cancel</button>
        </div>
      ) : stops.length < 3 && origin && (
        <button type="button" className="btn btn-link btn-sm ps-0" onClick={() => setAddingStop(true)}><i className="bi bi-plus-circle me-1" />Add stop</button>
      )}
      <div className="route-from"><i className="bi bi-geo-alt-fill text-danger" /><span className="route-from-value static text-truncate">{target.name}</span></div>

      <div className="route-modes" role="tablist">
        {TRAVEL.map((t) => (
          <button key={t.mode} type="button" role="tab" aria-selected={mode === t.mode} className={mode === t.mode ? "active" : ""} onClick={() => setMode(t.mode)}>
            <i className={`bi bi-${t.icon}`} /><span>{t.label}</span>
          </button>
        ))}
      </div>

      {busy && <div className="small text-muted py-3"><span className="spinner-border spinner-border-sm me-2" />Finding the best route…</div>}
      {err && !busy && <div className="alert alert-warning small mt-2">{err}</div>}
      {chosen && !busy && (
        <>
          <div className="route-cards" role="radiogroup" aria-label={options.length > 1 ? "Choose a route" : "Route"}>
            {options.map((r, i) => {
              const labels = r.labels || [];
              return (
                <button key={i} type="button" role="radio" aria-checked={pick === i} className={`route-card ${pick === i ? "active" : ""}`} onClick={() => choose(i)}>
                  <div className="d-flex align-items-baseline gap-2">
                    <span className="route-card-no">Route {i + 1}</span>
                    {labels.includes("fastest") && <span className="badge text-bg-success">Fastest</span>}
                    {labels.includes("shortest") && <span className="badge text-bg-primary">Shortest</span>}
                  </div>
                  <div className="route-card-main"><b>{fmtDuration(r.duration_s)}</b><span>{fmtKm(r.distance_m / 1000)}</span></div>
                  {(r.main_roads?.length || r.summary) && <div className="route-card-via text-truncate">via {(r.main_roads?.length ? r.main_roads : [r.summary!]).join(", ")}</div>}
                  {options.length > 1 && i > 0 && options[0].duration_s < r.duration_s && (
                    <div className="route-card-note">{fmtDuration(r.duration_s - options[0].duration_s)} slower{r.distance_m < options[0].distance_m ? `, ${fmtKm((options[0].distance_m - r.distance_m) / 1000)} shorter` : ""}</div>
                  )}
                </button>
              );
            })}
          </div>
          <div className="small text-muted mb-2">
            {mode === "car" ? "Typical travel times without live traffic." : "Using paths suited to this mode."}{options.length === 1 ? " The router found one route." : ""}
          </div>
          <div className="d-grid gap-2 mb-3">
            <button type="button" className="btn btn-accent btn-lg" onClick={() => setNavigating(true)}><i className="bi bi-cursor-fill me-1" />Start navigation</button>
            <div className="d-flex gap-2">
              <a className="btn btn-outline-primary btn-sm flex-grow-1" href={directionsUrl(target, { mode, origin: origin?.at })} target="_blank" rel="noopener noreferrer">
                <i className="bi bi-box-arrow-up-right me-1" />Open in maps app
              </a>
              <button type="button" className="btn btn-outline-primary btn-sm flex-grow-1" onClick={async () => {
                const url = window.location.href;
                try {
                  if (navigator.share) await navigator.share({ title: `Route to ${target.name}`, url });
                  else { await navigator.clipboard.writeText(url); toast("Route link copied."); }
                } catch { /* cancelled */ }
              }}><i className="bi bi-share me-1" />Share route</button>
            </div>
            {user?.role === "student" && origin && (
              <button type="button" className="btn btn-outline-primary btn-sm" onClick={async () => {
                try {
                  await api("/student/routes/", { body: {
                    name: `${origin.label === "Your location" ? "My location" : origin.label} → ${target.name}`.slice(0, 80),
                    from_label: origin.label, from_lat: origin.at.lat.toFixed(6), from_lng: origin.at.lng.toFixed(6),
                    to_label: target.name, to_lat: target.location.lat.toFixed(6), to_lng: target.location.lng.toFixed(6), mode,
                    target: new URLSearchParams(window.location.search).get("company") ? `company=${new URLSearchParams(window.location.search).get("company")}` : "",
                  } });
                  toast("Route saved. Find it under Saved → Routes.");
                } catch (e: any) { toast(e.message, "danger"); }
              }}><i className="bi bi-bookmark-star me-1" />Save route</button>
            )}
          </div>
          <div className="along-route mb-3">
            {!along ? (
              <button type="button" className="btn btn-outline-primary btn-sm w-100" onClick={() => findAlong(1)} disabled={alongBusy}>
                {alongBusy ? <span className="spinner-border spinner-border-sm me-1" /> : <i className="bi bi-search me-1" />}Companies hiring along this route
              </button>
            ) : (
              <>
                <div className="d-flex align-items-center gap-2 mb-1">
                  <span className="small fw-semibold flex-grow-1">Along the route (within</span>
                  <select className="form-select form-select-sm w-auto" value={along.km} onChange={(e) => findAlong(Number(e.target.value))} aria-label="Distance from the route">
                    {[0.5, 1, 2, 5].map((k) => <option key={k} value={k}>{k} km</option>)}
                  </select>
                  <span className="small fw-semibold">)</span>
                </div>
                {along.results.length ? along.results.map((c) => (
                  <div key={c.id} className="d-flex align-items-center gap-2 py-1 border-bottom small">
                    <Link className="flex-grow-1 min-w-0 text-truncate" to={`/map?company=${c.slug}`}><b>{c.name}</b> <span className="text-muted">· {c.office} · {fmtKm(c.off_route_km)} off route</span></Link>
                    {c.open_count > 0 && <span className="chip chip-green">{c.open_count} open</span>}
                    {stops.length < 3 && <button type="button" className="btn btn-ghost btn-sm" title="Add as a stop" aria-label={`Add ${c.name} as a stop`} onClick={() => setStops([...stops, { label: c.name, at: c.location }])}><i className="bi bi-plus-circle" /></button>}
                  </div>
                )) : <div className="small text-muted">No verified companies within {along.km} km of this route.</div>}
              </>
            )}
          </div>
          <ol className="route-steps">
            {chosen.steps.map((s, i) => (
              <li key={i}>
                <i className={`bi bi-${stepIcon(s.type, s.modifier)}`} />
                <span className="flex-grow-1">{s.instruction}</span>
                {s.distance_m > 0 && <small className="text-muted text-nowrap">{fmtKm(s.distance_m / 1000)}</small>}
              </li>
            ))}
          </ol>
          <div className="small text-muted">Routes © OpenStreetMap contributors · OSRM</div>
        </>
      )}
      {!origin && <p className="small text-muted mt-3">Choose where you're starting from to see the route, travel time and turn-by-turn directions.</p>}
    </div>
  );
}

// ------------------------------------------------------------------ page

/** Village border tiles: from the website's own edge function when it's there (production), so
 *  the many tile requests never reach the API server; otherwise from the API server. */
function useVillageTiles() {
  const [tiles, setTiles] = useState<VillageTiles | null>(null);
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const r = await fetch("/tiles/villages/info");
        if (r.ok && (r.headers.get("Content-Type") || "").includes("application/json")) {
          const t = (await r.json()) as VillageTiles;
          if (t.available) { if (live) setTiles(t); return; }
        }
      } catch { /* not deployed with the edge function */ }
      try {
        const t = await api<VillageTiles>("/geo/tiles/villages/");
        if (live) setTiles(t);
      } catch { /* no village layer */ }
    })();
    return () => { live = false; };
  }, []);
  return tiles;
}

export default function MapPage() {
  useDocumentTitle("Companies map");
  const { meta } = useMeta();
  const toast = useToast();
  const [query, update] = useQueryState();
  const params = { q: query.q || "", category: query.category || "", hiring: query.hiring || "", kind: query.kind || "", area: query.area || "",
    internship_type: query.internship_type || "", duration: query.duration || "" };
  const radius = RADII.includes(Number(query.radius)) ? Number(query.radius) : 0;
  // Where distances are measured from: you (GPS), a searched place, or a chosen city. Sent to the
  // API rounded to ~100 m so PostGIS can filter by radius and sort nearest-first.
  const [origin, setOrigin] = useState<Origin | null>(null);
  const geo = origin ? { near: coarse(origin.at), radius_km: radius ? String(radius) : "" } : {};
  // Up to 500 companies load at once; past that (the API says "truncated") only those in view load,
  // refreshed as the map moves, so the page never pulls every company.
  const [viewBox, setViewBox] = useState("");
  const [byView, setByView] = useState(false);
  const { data, error, loading, reload } = useApi<{ count: number; results: MapCompany[]; truncated: boolean }>("/companies/map/",
    { ...params, ...geo, ...(byView && !origin && viewBox ? { bbox: viewBox } : {}) });
  useEffect(() => { if (data?.truncated && !origin && !byView) setByView(true); }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const [q, setQ] = useState(params.q);
  const [focus, setFocus] = useState(false);
  const [me, setMe] = useState<LatLng | null>(null);
  useEffect(() => {
    if (linked.current || !("geolocation" in navigator)) return;
    let live = true;
    const go = () => locateMe().then((p) => { if (live) { setMe(p); setStartAt(p); } }).catch(() => { /* denied or unavailable */ });
    const perms = (navigator as any).permissions;
    if (perms?.query) perms.query({ name: "geolocation" }).then((st: any) => { if (st.state !== "denied") go(); }).catch(go);
    else go();
    return () => { live = false; };
  }, []);
  const [locating, setLocating] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [styleKey, setStyleKey] = useState<MapStyleKey>("streets");
  const [tilt, setTilt] = useState(false);
  const [resetN, setResetN] = useState(0);
  const [otherPlace, setOtherPlace] = useState("");
  const [places, setPlaces] = useState<MapPlace[]>([]);
  const [zoom, setZoom] = useState(4);
  // Directions open? Also true when the page is opened from a shared route link (?dir=1&from=lat,lng&mode=car).
  const [routing, setRouting] = useState(query.dir === "1");
  const shared = useRef(query.dir === "1" ? (() => {
    const [la, ln] = String(query.from || "").split(",").map(Number);
    const mode = (["car", "bike", "foot"].includes(query.mode) ? query.mode : "car") as TravelMode;
    return { origin: Number.isFinite(la) && Number.isFinite(ln) && query.from ? { label: "Shared start point", at: { lat: la, lng: ln } } : null, mode };
  })() : undefined);
  const [fix, setFix] = useState<NavFix | null>(null);
  const [route, setRoute] = useState<Route | null>(null);
  const [searched, setSearched] = useState<MapPlace | null>(null);
  const [placeMeta, setPlaceMeta] = useState({ kind: "", local: "" });
  const [area, setArea] = useState<SearchArea | null>(null);
  const villageTiles = useVillageTiles();
  const [showBorder, setShowBorder] = useState(true);
  // Administrative borders: fetched by zoom level and view, kept while the page is open.
  const [adminOn, setAdminOn] = useState(true);
  const adminCache = useRef(new Map<number, any>());
  const adminDone = useRef(new Set<string>());
  const [admin, setAdmin] = useState<any>(null);
  // Border data version: part of every border request, so shapes cached by the browser before the
  // borders were re-imported (whose area ids no longer exist) are never used.
  const adminVer = useRef<Promise<string> | null>(null);
  const lastView = useRef<{ bbox: [number, number, number, number]; z: number } | null>(null);
  const borderVersion = () => (adminVer.current ??= api<{ stamp?: string }>("/geo/areas/coverage/")
    .then((c) => c.stamp || "").catch(() => ""));
  const [areaSel, setAreaSel] = useState<AreaDetail | null>(null);
  const [fitBox, setFitBox] = useState<{ box: [number, number, number, number]; n: number } | null>(null);
  const addAdmin = (features: any[]) => {
    let added = false;
    for (const f of features) {
      if (f?.properties?.id != null && !adminCache.current.has(f.properties.id)) { adminCache.current.set(f.properties.id, f); added = true; }
    }
    if (added) setAdmin({ type: "FeatureCollection", features: [...adminCache.current.values()] });
  };
  const loadAdmin = async (bbox: [number, number, number, number], z: number) => {
    lastView.current = { bbox, z };
    const v = await borderVersion();
    // States once for all of India; finer levels per ~1° tile of the view (so panning reuses them).
    const want: string[] = [];
    const reqs: { levels: string[]; box: number[] }[] = [];
    if (!adminDone.current.has("state")) { adminDone.current.add("state"); reqs.push({ levels: ["state"], box: [60, 5, 100, 38] }); }
    const fine = adminLevelsAt(z).filter((l) => l !== "state");
    if (fine.length) {
      const step = z < 7 ? 4 : z < 9 ? 1 : 0.25;
      const [w, s, e, n] = [Math.floor(bbox[0] / step) * step, Math.floor(bbox[1] / step) * step, Math.ceil(bbox[2] / step) * step, Math.ceil(bbox[3] / step) * step];
      const levels = fine.filter((l) => { const k = `${l}:${step}:${w},${s},${e},${n}`; if (adminDone.current.has(k)) return false; want.push(k); return true; });
      if (levels.length) reqs.push({ levels, box: [w, s, e, n] });
    }
    for (const r of reqs) {
      try {
        const fc = await api<{ features: any[] }>("/geo/areas/", { params: { level: r.levels.join(","), bbox: r.box.map((x) => x.toFixed(3)).join(","), v } });
        addAdmin(fc.features);
      } catch { want.forEach((k) => adminDone.current.delete(k)); if (r.levels[0] === "state") adminDone.current.delete("state"); }
    }
    if (adminCache.current.size > 6000) {  // keep memory bounded on long sessions
      for (const [id, f] of adminCache.current) { if (f.properties.level !== "state" && adminCache.current.size > 4000) adminCache.current.delete(id); }
      adminDone.current = new Set(["state"]);
    }
  };
  const pickArea = async (id: number, fit = false) => {
    try {
      const d = await api<AreaDetail>(`/geo/areas/${id}/`);
      addAdmin([{ type: "Feature", id: d.id, properties: { id: d.id, level: d.level, name: d.name }, geometry: d.geometry }]);
      setAreaSel(d);
      select(null);
      if (fit) setFitBox({ box: d.bbox, n: Date.now() });
    } catch (e: any) {
      if (e?.status === 404) {
        // The borders were updated since this page loaded: fetch the new ones for this view.
        adminVer.current = Promise.resolve(String(Date.now()));
        adminCache.current.clear();
        adminDone.current.clear();
        setAdmin(null);
        if (lastView.current) loadAdmin(lastView.current.bbox, lastView.current.z);
        toast("The borders were just updated. Tap the area again.", "info");
      } else toast("Couldn't load that area. Try again.", "danger");
    }
  };
  // Back to no starting point: no distance sorting, radius or area outline.
  const clearOrigin = () => { setOrigin(null); setOtherPlace(""); setArea(null); update({ radius: "" }, false); };
  const [streetView, setStreetView] = useState(false);
  const [layers, setLayers] = useState<LayerState>({ heatmap: false, heatOpacity: 0.75, terrain: false, terrainShade: 0.5 });
  const [layersOpen, setLayersOpen] = useState(false);
  const [measuring, setMeasuring] = useState(false);
  const navigate = useNavigate();
  // Reopen where the user left the map, unless the link asks for something specific.
  const linked = useRef(["q", "category", "company", "place", "dir", "at", "hiring", "kind", "radius", "near"].some((k) => query[k]));
  const [initialView] = useState(() => (linked.current ? null : savedMapView()));
  // Open on the user's own location (unless the link asks for something else). Browsers ask for
  // permission the first time; if it's refused, the map stays on the last view or all of India.
  const [startAt, setStartAt] = useState<LatLng | null>(null);
  // A student's saved Home / College, as one-tap starting points.
  const auth = useAuth();
  const [myPlaces, setMyPlaces] = useState<{ label: string; icon: string; at: LatLng }[]>([]);
  useEffect(() => {
    if (auth.user?.role !== "student") { setMyPlaces([]); return; }
    api<any>("/student/profile/").then((p) => setMyPlaces([
      ...(p.home_lat ? [{ label: p.home_label || "Home", icon: "house-door", at: { lat: Number(p.home_lat), lng: Number(p.home_lng) } }] : []),
      ...(p.college_lat ? [{ label: p.college_label || "College", icon: "mortarboard", at: { lat: Number(p.college_lat), lng: Number(p.college_lng) } }] : []),
    ])).catch(() => setMyPlaces([]));
  }, [auth.user?.role]);
  const [recent, setRecent] = useState<RecentSearch[]>(loadRecent);
  const remember = (r: RecentSearch) => setRecent((cur) => addRecent(cur, r));
  // Nearby useful places (OpenStreetMap), loaded for the map view when zoomed in.
  const [nearbyKinds, setNearbyKinds] = useState<string[]>([]);
  const [amenities, setAmenities] = useState<Amenity[]>([]);
  const [amenityHint, setAmenityHint] = useState("");
  const amenitySeq = useRef(0);
  // With a distance set (up to 25 km), nearby places are the ones within it, nearest first; otherwise
  // the ones in view.
  const nearRef = useRef<{ near: string; radius_km: string } | null>(null);
  nearRef.current = geo.near && radius && radius <= 25 ? { near: geo.near, radius_km: String(radius) } : null;
  const loadAmenities = async (bbox: [number, number, number, number] | null, z: number, kinds: string[]) => {
    const id = ++amenitySeq.current;
    const near = nearRef.current;
    if (!kinds.length || (!bbox && !near)) { setAmenities([]); setAmenityHint(""); return; }
    if (!near && z < 11) { setAmenities([]); setAmenityHint("Zoom in to see nearby places."); return; }
    try {
      const where = near || { bbox: bbox!.join(",") };
      const r = await api<{ results: Amenity[]; zoom_in: boolean }>("/geo/amenities/", { params: { ...where, kinds: kinds.join(",") } });
      if (id !== amenitySeq.current) return;
      setAmenities(r.results);
      setAmenityHint(r.zoom_in ? "Zoom in to see nearby places." : r.results.length ? (near && r.results.length >= 300 ? "Showing the nearest 300." : "")
        : near ? `None of these within ${near.radius_km} km yet.` : "None of these in this area yet.");
    } catch { if (id === amenitySeq.current) { setAmenities([]); setAmenityHint("Couldn't load nearby places."); } }
  };
  // Pin the searched place at once; draw its outline when OpenStreetMap has one (villages often don't).
  const AREA_KINDS: Record<string, string> = { city: "city", town: "town", village: "village", hamlet: "village", locality: "locality",
    suburb: "locality", neighbourhood: "locality", quarter: "locality", district: "district", county: "district", state_district: "district", state: "state", country: "country" };
  const showArea = (label: string, at: LatLng, kind: string, pin = true, osm = "") => {
    const k = AREA_KINDS[kind];
    setPlaceMeta({ kind: k || kind, local: "" });
    // Villages, localities and towns: the official (Survey of India) unit under the pin; cities: only
    // when OpenStreetMap / the city-limits data has no border for them.
    const tiles = k === "village" || k === "locality" ? "village" : k === "town" ? "town" : k === "city" ? "city" : undefined;
    setArea({ label, at, outline: null, bbox: null, pin, approxKm: null, tiles });
    setShowBorder(true);
    if (!k) return;  // a street, shop or building: just the pin
    const mark = (r: { result: { geometry: any; bbox: [number, number, number, number]; source?: string; builtup?: boolean } | null } | null) =>
      setArea((cur) => (cur && cur.at.lat === at.lat && cur.at.lng === at.lng
        // No circles: a real border, else the official unit (tiles), else the built-up area, else just the pin.
        ? (r?.result ? { ...cur, outline: r.result.geometry, bbox: r.result.bbox, source: r.result.source, builtup: !!r.result.builtup, checked: true }
          : { ...cur, checked: true })
        : cur));
    api<{ result: { geometry: any; bbox: [number, number, number, number]; source?: string; builtup?: boolean } | null; approx_km: number | null }>("/geo/boundary/", { params: { at: `${at.lat},${at.lng}`, kind: k, name: label, ...(osm ? { osm } : {}) } })
      .then(mark)
      .catch(() => mark(null));
  };
  const viewport = useRef<[number, number, number, number] | null>(null);
  const geoResults = useGeoSearch(focus ? q : "", me);

  useEffect(() => {
    const t = setTimeout(() => { if (q !== params.q) update({ q }); }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  // Filtered (radius) and ordered (nearest first) by the server.
  const companies = useMemo(() => data?.results || [], [data]);

  // Real offices (not on InternConnect yet) inside the visible area.
  const placeSeq = useRef(0);
  const loadPlaces = useCallback(async (bbox: [number, number, number, number] | null, z: number) => {
    const id = ++placeSeq.current;
    if (!bbox || z < PLACES_MIN_ZOOM || params.hiring || params.kind || params.internship_type || params.duration) { setPlaces([]); return; }
    try {
      const r = await api<{ results: MapPlace[] }>("/places/map/", { params: { bbox: bbox.map((n) => n.toFixed(4)).join(","), q: params.q, category: params.category, ...(radius > 50 ? { near: geo.near } : geo) } });
      if (id === placeSeq.current) setPlaces(r.results);
    } catch { if (id === placeSeq.current) setPlaces([]); }
  }, [params.q, params.category, params.hiring, params.kind, params.internship_type, params.duration, geo.near, geo.radius_km]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadPlaces(viewport.current, zoom); }, [loadPlaces]); // eslint-disable-line react-hooks/exhaustive-deps
  const vpTimer = useRef<number | undefined>(undefined);
  const kindsRef = useRef(nearbyKinds);
  kindsRef.current = nearbyKinds;
  const onViewport = useCallback((bbox: [number, number, number, number], z: number) => {
    viewport.current = bbox;
    setZoom(z);
    // Padded, rounded view box: small pans reuse the same request (and its cache).
    const r = (x: number, f: (n: number) => number) => (f(x * 10) / 10).toFixed(1);
    const padX = (bbox[2] - bbox[0]) * 0.25, padY = (bbox[3] - bbox[1]) * 0.25;
    setViewBox([r(bbox[0] - padX, Math.floor), r(bbox[1] - padY, Math.floor), r(bbox[2] + padX, Math.ceil), r(bbox[3] + padY, Math.ceil)].join(","));
    window.clearTimeout(vpTimer.current);
    vpTimer.current = window.setTimeout(() => { loadPlaces(bbox, z); loadAmenities(bbox, z, kindsRef.current); loadAdmin(bbox, z); }, 300);
  }, [loadPlaces]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadAmenities(viewport.current, zoom, nearbyKinds); }, [geo.near, geo.radius_km]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggleKind = (k: string) => {
    const next = nearbyKinds.includes(k) ? nearbyKinds.filter((x) => x !== k) : [...nearbyKinds, k];
    setNearbyKinds(next);
    loadAmenities(viewport.current, zoom, next);
  };
  // Tapping a nearby place opens it like a searched place: details, distance and directions.
  const openAmenity = (a: Amenity) => {
    const id = `amenity:${a.id}`;
    setSearched({ id, name: a.name, kind: "search", category: a.kind_label, category_slug: null, city_name: a.address,
      address: a.address, website: a.website, location: { lat: a.lat, lng: a.lng, precise: true } });
    update({ place: id, company: "", dir: "", from: "", mode: "" }, false);
  };

  const allPlaces = useMemo(() => (searched ? [...places, searched] : places), [places, searched]);

  const selection: Selection = query.company ? { kind: "company", id: companies.find((c) => c.slug === query.company)?.id || "" }
    : query.place ? { kind: "place", id: query.place } : null;
  const selCompany = selection?.kind === "company" ? companies.find((c) => c.id === selection.id) || null : null;
  const selPlace = selection?.kind === "place" ? allPlaces.find((p) => p.id === selection.id) || null : null;
  const target: Target | null = selCompany || selPlace;

  const noRoute = { dir: "", from: "", mode: "" };
  const select = (s: Selection) => {
    setRouting(false);
    setSheetOpen(false);
    if (!s) return update({ company: "", place: "", ...noRoute }, false);
    if (s.kind === "company") update({ company: companies.find((c) => c.id === s.id)?.slug || "", place: "", ...noRoute }, false);
    else update({ place: s.id, company: "", ...noRoute }, false);
  };

  const nearMe = async () => {
    setLocating(true);
    try { const p = await locateMe(); setMe(p); setOrigin({ label: "you", at: p }); setArea(null); return p; }
    catch (e: any) { toast(`${e.message} You can search for an area, postcode or city instead.`, "danger"); return null; }
    finally { setLocating(false); }
  };
  const setRadius = async (km: string) => {
    if (km && !origin && !(await nearMe())) return;
    update({ radius: km }, false);
  };

  // A dropped pin (right-click / long-press menu, or a shared ?at= link): named from the nearest address.
  const dropPin = async (at: LatLng, then?: "route") => {
    const id = `geo:${at.lat.toFixed(6)},${at.lng.toFixed(6)}`;
    const pin = (name: string, address: string) => setSearched({ id, name, kind: "search", category: null, category_slug: null, city_name: address,
      address, location: { lat: at.lat, lng: at.lng, precise: true } });
    pin("Dropped pin", fmtCoords(at));
    update({ place: id, company: "", q: "", at: "", ...noRoute }, false);
    if (then === "route") setRouting(true);
    try {
      const r = await api<{ result: { name: string; label: string } | null }>("/geo/reverse/", { params: { at: `${at.lat},${at.lng}` } });
      if (r.result) pin(r.result.name || "Dropped pin", [r.result.label, fmtCoords(at)].filter(Boolean).join(" · "));
    } catch { /* coordinates are enough */ }
  };
  const shareUrl = (at: LatLng) => `${window.location.origin}/map?at=${at.lat.toFixed(6)},${at.lng.toFixed(6)}`;
  const onContext = async (action: ContextAction, at: LatLng) => {
    if (action === "copy") {
      try { await navigator.clipboard.writeText(fmtCoords(at)); toast(`Copied ${fmtCoords(at)}`); } catch { toast(fmtCoords(at)); }
    } else if (action === "share") {
      const url = shareUrl(at);
      if (navigator.share) { navigator.share({ title: "Location on InternConnect", url }).catch(() => { /* cancelled */ }); }
      else { try { await navigator.clipboard.writeText(url); toast("Link to this spot copied."); } catch { toast(url); } }
    } else if (action === "nearby") {
      setOrigin({ label: "this spot", at });
      setArea({ label: "Chosen spot", at, outline: null, bbox: null, pin: true, approxKm: null });
      if (!radius) update({ radius: "5" }, false);
    } else {
      dropPin(at, action === "directions" ? "route" : undefined);
    }
  };
  const sharedAt = useRef(query.at ? String(query.at) : "");
  useEffect(() => {
    if (!sharedAt.current) return;
    const [la, ln] = sharedAt.current.split(",").map(Number);
    sharedAt.current = "";
    if (Number.isFinite(la) && Number.isFinite(ln) && Math.abs(la) <= 90 && Math.abs(ln) <= 180) {
      dropPin({ lat: la, lng: ln });
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Smart search: "paid pharmacy internships in Vadodara" -> the Internships page with those filters.
  const smart: SmartQuery | null = focus && looksLikeSmartQuery(q) ? parseSmartQuery(q, meta?.categories || []) : null;
  const [smartBusy, setSmartBusy] = useState(false);
  const runSmart = async (s: SmartQuery) => {
    setSmartBusy(true);
    try {
      const sp = new URLSearchParams();
      Object.entries(smartQueryParams(s)).forEach(([k, v]) => ([] as string[]).concat(v).forEach((x) => sp.append(k, x)));
      if (s.place) {
        const state = (meta?.states || []).find((st) => st.toLowerCase() === s.place.toLowerCase());
        if (state) sp.set("state", state);
        else {
          const r = await api<{ results: { id: number; name: string }[] }>("/geo/places/", { params: { q: s.place, limit: "1" } });
          const hit = r.results[0];
          if (!hit) { toast(`Couldn't find a place called ${s.place}.`, "danger"); return; }
          if (s.placeMode === "in" && !s.distance) sp.set("city", String(hit.id));
          else { sp.set("near", String(hit.id)); if (!sp.get("distance")) sp.set("distance", "25"); }
        }
      } else if (s.nearMe) {
        const p = me || (await locateMe().catch((e) => { toast(`${e.message} Add a city to your search instead.`, "danger"); return null; }));
        if (!p) return;
        sp.set("near_point", `${p.lat.toFixed(3)},${p.lng.toFixed(3)}`);
        if (!sp.get("distance")) sp.set("distance", "25");
        sp.set("sort", "distance");
      }
      navigate(`${s.kind === "job" ? "/jobs" : "/internships"}?${sp.toString()}`);
    } catch { toast("Couldn't run that search. Try again.", "danger"); }
    finally { setSmartBusy(false); }
  };

  // Voice search (browsers with speech recognition, e.g. Chrome and Edge).
  const SpeechRec: any = typeof window !== "undefined" ? (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition : null;
  const [listening, setListening] = useState(false);
  const voice = () => {
    if (!SpeechRec || listening) return;
    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (e: any) => { const text = e.results?.[0]?.[0]?.transcript || ""; if (text) { setQ(text); setFocus(true); } };
    rec.onerror = (e: any) => { if (e.error === "not-allowed") toast("Allow the microphone to search by voice.", "danger"); };
    rec.onend = () => setListening(false);
    setListening(true);
    try { rec.start(); } catch { setListening(false); }
  };

  // Address / area search result -> temporary pin, selected.
  const goTo = (r: GeoResult) => {
    const id = `geo:${r.lat},${r.lng}`;
    remember({ name: r.name, label: r.label, lat: r.lat, lng: r.lng, type: r.type, area: r.area, osm: r.osm });
    setFocus(false);
    setQ("");
    setOrigin({ label: r.name, at: { lat: r.lat, lng: r.lng } });
    showArea(r.name, { lat: r.lat, lng: r.lng }, r.area || r.type, false, r.osm);  // the searched pin below marks the spot
    setSearched({ id, name: r.name, kind: "search", category: null, category_slug: null, city_name: r.label, address: r.label, location: { lat: r.lat, lng: r.lng, precise: true } });
    update({ q: "", place: id, company: "" }, false);
  };
  // A place name tapped on the map: show it like a search result, with its area outlined.
  const KIND_LABEL: Record<string, string> = { country: "Country", state: "State", city: "City", town: "Town", village: "Village", hamlet: "Village",
    suburb: "Locality", quarter: "Locality", neighbourhood: "Locality" };
  const tapPlace = (p: MapPlaceLabel) => {
    if (p.route) setTimeout(() => setRouting(true), 0);
    const id = `geo:${p.at.lat},${p.at.lng}`;
    setOrigin({ label: p.name, at: p.at });
    showArea(p.name, p.at, p.kind, false);
    setPlaceMeta({ kind: p.kind, local: p.local || "" });
    remember({ name: p.name, label: KIND_LABEL[p.kind] || "", lat: p.at.lat, lng: p.at.lng, type: p.kind, area: p.kind });
    setSearched({ id, name: p.name, kind: "search", category: KIND_LABEL[p.kind] || null, category_slug: null, city_name: KIND_LABEL[p.kind] || "",
      address: "", location: { lat: p.at.lat, lng: p.at.lng, precise: true } });
    update({ q: "", place: id, company: "" }, false);
  };
  const matching = focus && q.trim().length >= 2 ? companies.filter((c) => c.name.toLowerCase().includes(q.toLowerCase())).slice(0, 4) : [];

  let panel: ReactNode = null;
  if (routing && target) {
    panel = <RoutePanel target={target} me={me} setMe={setMe} onRoute={setRoute} start={shared.current}
      onClose={() => { setRouting(false); shared.current = undefined; update(noRoute, false); }}
      onFix={(f) => { setFix(f); if (f) setMe(f.at); }}
      onShareState={(o, mode) => update({ dir: "1", from: o ? `${o.lat.toFixed(5)},${o.lng.toFixed(5)}` : "", mode }, false)} />;
  } else if (selCompany) {
    panel = <CompanyPanel c={selCompany} origin={origin} onClose={() => select(null)} onRoute={() => setRouting(true)} />;
  } else if (selPlace?.kind === "search") {
    panel = <SearchedPlacePanel p={selPlace} kind={placeMeta.kind} local={placeMeta.local}
      onClose={() => { setSearched(null); select(null); clearOrigin(); }} onRoute={() => setRouting(true)} />;
  } else if (selPlace) {
    panel = <PlacePanel key={selPlace.id} base={selPlace} origin={origin} onClose={() => select(null)} onRoute={() => setRouting(true)} />;
  } else if (areaSel) {
    panel = <AreaPanel a={areaSel} onClose={() => setAreaSel(null)} onPick={(id) => pickArea(id, true)}
      showing={params.area === String(areaSel.id)}
      onShow={() => { const on = params.area === String(areaSel.id); update({ area: on ? "" : String(areaSel.id) }); if (!on) { setAreaSel(null); setFitBox({ box: areaSel.bbox, n: Date.now() }); } }} />;
  }

  const listPlaces = allPlaces.filter((p) => p.kind !== "search").slice(0, 60);
  const areaName = params.area ? (adminCache.current.get(Number(params.area))?.properties?.name as string | undefined) || "the chosen area" : "";

  return (
    <div className={`map-shell ${panel ? "has-selection" : ""} ${sheetOpen ? "sheet-open" : ""}`}>
      <aside className="map-side">
        <div className="map-toolbar">
          <div className="position-relative">
            <div className="input-group">
              <span className="input-group-text bg-white"><i className="bi bi-search" /></span>
              <input className="form-control" type="search" value={q} onChange={(e) => setQ(e.target.value)} onFocus={() => setFocus(true)}
                onBlur={() => setTimeout(() => setFocus(false), 200)} placeholder="Search companies, areas, or “paid internships near me”" aria-label="Search the map"
                onKeyDown={(e) => { if (e.key === "Enter" && smart) { e.preventDefault(); runSmart(smart); } }} />
              {SpeechRec && (
                <button type="button" className={`btn ${listening ? "btn-danger" : "btn-outline-secondary"} bg-white`} onClick={voice}
                  aria-label={listening ? "Listening…" : "Search by voice"} title="Search by voice" style={listening ? { color: "#fff" } : undefined}>
                  <i className={`bi bi-${listening ? "mic-fill" : "mic"}`} />
                </button>
              )}
            </div>
            {focus && !q.trim() && recent.length > 0 && (
              <div className="map-suggest" aria-label="Recent searches">
                <div className="d-flex justify-content-between align-items-center px-3 pt-2 small text-muted">
                  <span>Recent searches</span>
                  <button type="button" className="btn btn-link btn-sm p-0" onMouseDown={(e) => e.preventDefault()} onClick={() => setRecent(clearRecent())}>Clear</button>
                </div>
                {recent.map((r, i) => (
                  <button type="button" key={i} onMouseDown={(e) => e.preventDefault()} onClick={() => goTo(r)}>
                    <i className="bi bi-clock-history" /><span><b>{r.name}</b>{r.label && <small className="d-block text-muted">{r.label}</small>}</span>
                  </button>
                ))}
              </div>
            )}
            {focus && (smart || matching.length > 0 || geoResults.length > 0) && (
              <div className="map-suggest">
                {smart && (
                  <button type="button" className="map-smart" onMouseDown={(e) => e.preventDefault()} onClick={() => runSmart(smart)} disabled={smartBusy}>
                    {smartBusy ? <span className="spinner-border spinner-border-sm" /> : <i className="bi bi-stars text-primary" />}
                    <span><b>Search {smart.kind === "job" ? "jobs" : "internships"}</b><small className="d-block text-muted">{describeSmartQuery(smart)}</small></span>
                  </button>
                )}
                {matching.map((c) => (
                  <button type="button" key={c.id} onMouseDown={(e) => e.preventDefault()} onClick={() => { setFocus(false); select({ kind: "company", id: c.id }); }}>
                    <i className="bi bi-patch-check-fill text-warning" /><span><b>{c.name}</b><small className="d-block text-muted">{c.city_name}</small></span>
                  </button>
                ))}
                {geoResults.map((r, i) => (
                  <button type="button" key={i} onMouseDown={(e) => e.preventDefault()} onClick={() => goTo(r)}>
                    <i className="bi bi-geo-alt" /><span><b>{r.name}</b>{r.label && <small className="d-block text-muted">{r.label}</small>}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="map-filters d-flex gap-2 mt-2">
            <select className="form-select form-select-sm flex-grow-1" value={params.category} onChange={(e) => update({ category: e.target.value })} aria-label="Field">
              <option value="">All fields</option>
              {meta?.categories.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
            </select>
            <select className="form-select form-select-sm w-auto" value={params.kind} onChange={(e) => update({ kind: e.target.value })} aria-label="Opportunity type">
              <option value="">Internships &amp; jobs</option>
              <option value="internship">Internships</option>
              <option value="job">Jobs</option>
            </select>
            <select className="form-select form-select-sm w-auto" value={params.internship_type} onChange={(e) => update({ internship_type: e.target.value })} aria-label="Work type">
              <option value="">Any type</option>
              {(meta?.choices.internship_type || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            <select className="form-select form-select-sm w-auto" value={params.duration} onChange={(e) => update({ duration: e.target.value })} aria-label="Duration">
              <option value="">Any duration</option>
              {(meta?.choices.duration || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            <button type="button" className={`btn btn-sm ${params.hiring ? "btn-primary" : "btn-outline-primary"}`} aria-pressed={!!params.hiring} onClick={() => update({ hiring: params.hiring ? "" : "1" })}>
              <i className="bi bi-briefcase me-1" />Hiring now
            </button>
            <button type="button" className={`btn btn-sm ${origin?.label === "you" ? "btn-primary" : "btn-outline-primary"}`} aria-pressed={origin?.label === "you"}
              onClick={() => (origin?.label === "you" ? clearOrigin() : nearMe())} disabled={locating}>
              {locating ? <span className="spinner-border spinner-border-sm me-1" /> : <i className="bi bi-crosshair me-1" />}Near me
            </button>
            {myPlaces.map((p) => (
              <button key={p.icon} type="button" className={`btn btn-sm ${origin?.label === p.label ? "btn-primary" : "btn-outline-primary"}`}
                onClick={() => { if (origin?.label === p.label) clearOrigin(); else { setOrigin({ label: p.label, at: p.at }); setArea(null); } }} title={`Distances from ${p.label}`}>
                <i className={`bi bi-${p.icon} me-1`} />{p.icon === "house-door" ? "Home" : "College"}
              </button>
            ))}
          </div>
          <PlaceField label="Search around any city, town or village" hideLabel withMapResults className="mt-2 mb-0 place-field-sm"
            value={otherPlace} placeholder={origin && origin.label !== "you" ? `Around ${origin.label}` : "Search around any city, town or village…"}
            onChange={(id, p) => {
              setOtherPlace(id);
              if (!id) { clearOrigin(); return; }
              if (p) {
                setOrigin({ label: p.name, at: { lat: p.lat, lng: p.lng } });
                showArea(p.name, { lat: p.lat, lng: p.lng }, p.kind);
                remember({ name: p.name, label: p.label, lat: p.lat, lng: p.lng, type: p.kind });
              }
            }} />
          <div className="map-filters d-flex flex-nowrap gap-2 mt-2">
            <RadiusSlider km={radius} onChange={(km) => setRadius(km ? String(km) : "")} />
          </div>
          <div className="map-nearby mt-2" role="group" aria-label="Show nearby places">
            <span className="small text-muted me-1">Nearby:</span>
            {Object.entries(AMENITY_STYLE).map(([k, st]) => (
              <button key={k} type="button" className={`map-nearby-chip ${nearbyKinds.includes(k) ? "active" : ""}`} aria-pressed={nearbyKinds.includes(k)}
                style={{ ["--chip" as any]: st.color }} onClick={() => toggleKind(k)}>
                <i className={`bi bi-${st.icon}`} aria-hidden="true" />{st.label}
              </button>
            ))}
            {amenityHint && <div className="small text-muted w-100 mt-1">{amenityHint}</div>}
          </div>
          {showBorder && area && !area.outline && area.approxKm && (
            <div className="small text-muted mt-1"><i className="bi bi-info-circle me-1" aria-hidden="true" />
              OpenStreetMap has no border for {area.label}; the dashed circle (about {area.approxKm} km) is approximate.</div>
          )}
        </div>

        {panel || (
          <div className="map-list">
            <button type="button" className="map-list-head" onClick={() => setSheetOpen(!sheetOpen)} aria-expanded={sheetOpen}>
              <span className="sheet-grip" aria-hidden="true" />
              <span>{loading && !data ? "Loading companies…" : `${companies.length} verified on InternConnect${params.area && areaName ? ` in ${areaName}` : ""}${radius && origin ? ` within ${radius} km ${fromText(origin)}` : origin ? ` · nearest ${fromText(origin)} first` : ""}${listPlaces.length ? ` · ${listPlaces.length} other offices` : ""}`}</span>
            </button>
            {error ? <ErrorState error={error} retry={reload} /> : (
              <div className="map-list-body">
                {params.area && (
                  <div className="small text-muted px-3 py-2 border-bottom">
                    Only companies inside {areaName}. <button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={() => update({ area: "" })}>Show all</button>
                  </div>
                )}
                {companies.map((c) => <CompanyRow key={c.id} c={c} origin={origin} onClick={() => select({ kind: "company", id: c.id })} />)}
                {data && !companies.length && <div className="p-3 small text-muted">No verified companies match these filters yet.{radius ? " Try a larger distance." : ""}</div>}
                {data?.truncated && <div className="p-3 small text-muted"><i className="bi bi-zoom-in me-1" />Showing the first {companies.length}. Pick a city or distance to narrow down.</div>}
                {listPlaces.length > 0 && (
                  <>
                    <div className="map-list-section">Other offices in this area <span>· not on InternConnect yet</span></div>
                    {listPlaces.map((p) => <PlaceRow key={p.id} p={p} origin={origin} onClick={() => select({ kind: "place", id: p.id })} />)}
                  </>
                )}
                {!params.hiring && zoom < PLACES_MIN_ZOOM && (
                  <div className="p-3 small text-muted"><i className="bi bi-zoom-in me-1" />Zoom into a city to also see other real offices from OpenStreetMap.</div>
                )}
                <div className="p-3 border-top"><SuggestEdit about={null} /></div>
              </div>
            )}
          </div>
        )}
      </aside>
      <div className="map-main">
        <ExploreMap
          companies={companies} places={allPlaces} selection={selection} me={me} route={route} styleKey={styleKey} tilt={tilt}
          circle={origin && radius ? { at: origin.at, km: radius } : null} focus={origin?.at || null} area={area && !showBorder ? { ...area, outline: null, approxKm: null } : area}
          streetView={streetView} onStreetViewDone={() => setStreetView(false)} follow={fix}
          amenities={amenities} onAmenity={openAmenity} heatmap={layers.heatmap} heatOpacity={layers.heatOpacity}
          terrain={layers.terrain} terrainShade={layers.terrainShade} measuring={measuring} onMeasuringChange={setMeasuring}
          onContext={onContext} initialView={initialView} rememberView startAt={startAt}
          admin={admin} adminOn={adminOn} selectedArea={areaSel?.id ?? (params.area ? Number(params.area) : null)} onAreaClick={(id) => pickArea(id)} fitBox={fitBox}
          villages={adminOn && villageTiles?.available ? villageTiles : null}
          onPlaceLabel={tapPlace}
          onSelect={(s) => select(s)} onViewport={onViewport}
          fitKey={`${params.q}|${params.category}|${params.hiring}|${params.kind}|${params.internship_type}|${params.duration}|${params.area}|${!!data}|${origin ? `${origin.at.lat},${origin.at.lng}` : ""}|${radius}|${resetN}`}
        />
        <MapControls styleKey={styleKey} setStyleKey={setStyleKey} tilt={tilt} setTilt={setTilt} onReset={() => { setTilt(false); setResetN((n) => n + 1); }}
          layersOpen={layersOpen} setLayersOpen={setLayersOpen} layersOn={layers.heatmap || layers.terrain}
          measuring={measuring} setMeasuring={(on) => { setMeasuring(on); if (on) { setStreetView(false); toast("Tap points on the map to measure. Tap Area to measure a shape."); } }}
          streetView={streetView} setStreetView={(on) => { setStreetView(on); if (on) { setMeasuring(false); toast("Tap a street on the map to see street view there."); } }} />
        {layersOpen && <LayersPanel layers={layers} setLayers={setLayers} onClose={() => setLayersOpen(false)}
          border={area && (area.outline || area.approxKm) ? { name: area.label, on: showBorder, set: setShowBorder, source: area.source, approx: !area.outline } : null}
          admin={{ on: adminOn, set: setAdminOn }} />}
        {!panel && (
          <button type="button" className="map-view-toggle" onClick={() => setSheetOpen(!sheetOpen)} aria-pressed={sheetOpen}>
            <i className={`bi bi-${sheetOpen ? "map" : "list-ul"} me-1`} />{sheetOpen ? "Map view" : "List view"}
          </button>
        )}
      </div>
    </div>
  );
}
