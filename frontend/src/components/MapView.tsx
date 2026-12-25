// Vector maps (MapLibre GL). This module is code-split: only pages that show a map load it.
import maplibregl, { type GeoJSONSource, type Map as MLMap, type Marker } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import { mediaUrl } from "../lib/api";
import { placeInfo } from "../lib/placeInfo";
import { initials } from "../lib/format";
import { fmtArea, fmtCoords, fmtLength, pathKm, polygonAreaKm2 } from "../lib/measure";
import { INDIA_CENTER, TERRAIN_ATTRIBUTION, TERRAIN_TILES, streetViewUrls, styleFor, type LatLng, type MapCompany, type MapLocation, type MapPlace, type MapStyleKey, type Route, type Selection } from "../lib/maps";

const esc = (s: string) => s.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]!);
const isMobile = () => window.innerWidth < 992;

function createMap(el: HTMLElement, opts: { style?: MapStyleKey; center?: LatLng; zoom?: number; cooperative?: boolean; fullscreen?: boolean } = {}) {
  const c = opts.center || INDIA_CENTER;
  const map = new maplibregl.Map({
    container: el,
    style: styleFor(opts.style || "streets") as any,
    center: [c.lng, c.lat],
    zoom: opts.zoom ?? 4.2,
    maxZoom: 20,  // street-map detail stays sharp (vector); satellite photos go to zoom 19
    maxPitch: 70,
    attributionControl: { compact: true },
    cooperativeGestures: opts.cooperative,
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");
  map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
  if (opts.fullscreen) map.addControl(new maplibregl.FullscreenControl(), "bottom-right");
  return map;
}

/** Terrain layer: hill shading plus 3D relief (seen when the map is tilted). Re-applied after style changes. */
function applyTerrain(m: MLMap, on: boolean, shade = 0.5) {
  if (!m.isStyleLoaded()) return;
  if (on) {
    const dem = { type: "raster-dem" as const, tiles: [TERRAIN_TILES], tileSize: 256, encoding: "terrarium" as const, maxzoom: 15, attribution: TERRAIN_ATTRIBUTION };
    if (!m.getSource("ic-dem")) m.addSource("ic-dem", dem);
    if (!m.getSource("ic-shade-dem")) m.addSource("ic-shade-dem", dem);  // MapLibre wants a separate source for hillshade
    const firstLabel = m.getStyle().layers?.find((l) => l.type === "symbol")?.id;
    if (!m.getLayer("ic-hillshade")) {
      m.addLayer({ id: "ic-hillshade", type: "hillshade", source: "ic-shade-dem",
        paint: { "hillshade-exaggeration": shade, "hillshade-shadow-color": "#2f3b4d", "hillshade-highlight-color": "#ffffff" } }, firstLabel);
    } else {
      m.setPaintProperty("ic-hillshade", "hillshade-exaggeration", shade);
    }
    m.setTerrain({ source: "ic-dem", exaggeration: 1.4 });
  } else {
    if (m.getTerrain()) m.setTerrain(null);
    if (m.getLayer("ic-hillshade")) m.removeLayer("ic-hillshade");
  }
}

const VIEW_KEY = "ic-map-view";
/** The map position saved on this device (restored when the map page opens without a search). */
export function savedMapView(): { lat: number; lng: number; zoom: number } | null {
  try {
    const v = JSON.parse(localStorage.getItem(VIEW_KEY) || "null");
    return v && [v.lat, v.lng, v.zoom].every(Number.isFinite) ? v : null;
  } catch { return null; }
}

export type ContextAction = "what" | "directions" | "nearby" | "copy" | "share";

/** Administrative borders (states → wards) drawn under everything else; see core/areas.py. */
export type AdminLevel = "state" | "district" | "subdistrict" | "municipality" | "ward";
export const ADMIN_LEVELS: AdminLevel[] = ["state", "district", "subdistrict", "municipality", "ward"];
/** Which border levels are shown at a zoom (fewer lines when zoomed out). */
export function adminLevelsAt(z: number): AdminLevel[] {
  return ADMIN_LEVELS.filter((l) => z >= ({ state: 0, district: 5.5, subdistrict: 8, municipality: 9.5, ward: 12.5 } as const)[l]);
}
const ADMIN_FONT = ["Noto Sans Regular"];
const ADMIN_LINE: Record<AdminLevel, { color: string; width: [number, number]; dash: number[]; min: number }> = {
  state: { color: "#8b929c", width: [0.9, 1.8], dash: [4, 2], min: 0 },
  district: { color: "#a2a8b1", width: [0.6, 1.4], dash: [3, 2], min: 5.5 },
  subdistrict: { color: "#b3b8bf", width: [0.5, 1.2], dash: [1.5, 1.5], min: 8 },
  municipality: { color: "#8e96a3", width: [0.8, 1.6], dash: [1, 0], min: 9.5 },
  ward: { color: "#c1c6cc", width: [0.4, 1], dash: [2, 2], min: 12.5 },
};
// Name labels inside each area, each level within its own zoom band so they don't pile up.
const ADMIN_LABEL: Record<AdminLevel, { min: number; max: number; size: [number, number]; upper: boolean }> = {
  state: { min: 3.5, max: 7.5, size: [10, 14], upper: true },
  district: { min: 7, max: 9.8, size: [10, 12.5], upper: false },
  subdistrict: { min: 9.5, max: 11.8, size: [10, 12], upper: false },
  municipality: { min: 10.5, max: 13.5, size: [11, 13], upper: false },
  ward: { min: 13.5, max: 17, size: [10, 11], upper: false },
};
const CONTEXT_ITEMS: [string, string, string][] = [
  ["what", "geo-alt", "What's here?"],
  ["directions", "signpost-2", "Directions to here"],
  ["nearby", "bullseye", "Search around here"],
  ["measure", "rulers", "Measure distance from here"],
  ["copy", "clipboard", "Copy coordinates"],
  ["share", "share", "Share this location"],
  ["streetview", "person-walking", "Street view here"],
];

/** Make main roads visible when zoomed out (national and state highways from country level), on top of
 * whichever vector map style is active. Uses the style's own OpenMapTiles roads, so it costs no extra data. */
function addMajorRoads(m: MLMap) {
  if (!m.getSource("openmaptiles") || m.getLayer("ic-major-roads")) return;
  const firstLabel = m.getStyle().layers?.find((l) => l.type === "symbol")?.id;
  const dark = /dark/i.test(String((m.getStyle() as any).name || ""));
  const roads = ["match", ["get", "class"], ["motorway", "trunk", "primary"], true, false] as any;
  m.addLayer({
    id: "ic-major-roads-casing", type: "line", source: "openmaptiles", "source-layer": "transportation", minzoom: 4, maxzoom: 11,
    filter: roads, layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": dark ? "#0b1220" : "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1.4, 8, 3, 11, 5],
      "line-opacity": ["interpolate", ["linear"], ["zoom"], 9, 1, 11, 0] },
  }, firstLabel);
  m.addLayer({
    id: "ic-major-roads", type: "line", source: "openmaptiles", "source-layer": "transportation", minzoom: 4, maxzoom: 11,
    filter: roads, layout: { "line-join": "round", "line-cap": "round" },
    paint: {
      "line-color": ["match", ["get", "class"], "motorway", dark ? "#c98a3a" : "#f0a04b", "trunk", dark ? "#b58d48" : "#f6c26b", dark ? "#7d879c" : "#fbe3a0"],
      "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 8, 1.8, 11, 3.5],
      "line-opacity": ["interpolate", ["linear"], ["zoom"], 9, 1, 11, 0],  // the map's own roads take over when zoomed in
    },
  }, firstLabel);
}

function pinEl(html: string, cls = "") {
  const el = document.createElement("div");
  el.className = `map-marker ${cls}`;
  el.innerHTML = html;
  return el;
}

function companyPinHtml(c: { name: string; logo?: string | null; open_count?: number }) {
  const logo = c.logo ? `<img src="${esc(mediaUrl(c.logo) || "")}" alt="" />` : `<span>${esc(initials(c.name))}</span>`;
  const badge = c.open_count ? `<b class="map-pin-count">${c.open_count}</b>` : "";
  return `<div class="map-pin">${logo}${badge}</div><div class="map-label">${esc(c.name)}</div>`;
}

const canHover = () => typeof window !== "undefined" && window.matchMedia?.("(hover: hover) and (pointer: fine)").matches;

/** The card shown when the mouse is over a pin. Only facts we hold; nothing estimated. */
function hoverCardHtml(item: MapCompany | MapPlace, pinName: string) {
  if ("open_count" in item) {
    const c = item;
    const logo = c.logo ? `<img src="${esc(mediaUrl(c.logo) || "")}" alt="" />` : `<span>${esc(initials(c.name))}</span>`;
    const rating = c.average_rating != null && c.review_count
      ? `<span class="hc-rating"><i class="bi bi-star-fill"></i> ${c.average_rating.toFixed(1)}</span> <span class="hc-muted">(${c.review_count} review${c.review_count === 1 ? "" : "s"})</span>`
      : `<span class="hc-muted">No reviews yet</span>`;
    const roles = c.open_count
      ? [c.internships_count ? `${c.internships_count} internship${c.internships_count === 1 ? "" : "s"}` : "", c.jobs_count ? `${c.jobs_count} job${c.jobs_count === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · ") + " open"
      : "No open roles right now";
    const top = c.internships.slice(0, 2).map((l) => `<li>${esc(l.title)}</li>`).join("");
    return `<div class="hover-card">
      <div class="hc-head"><div class="hc-logo">${logo}</div><div><div class="hc-name">${esc(pinName)} <i class="bi bi-patch-check-fill hc-verified" title="Verified on InternConnect"></i></div>
      <div class="hc-muted">${esc([c.industry_name, c.city_name].filter(Boolean).join(" · "))}</div></div></div>
      ${c.tagline ? `<div class="hc-tagline">${esc(c.tagline)}</div>` : ""}
      <div class="hc-row">${rating}</div>
      <div class="hc-row ${c.open_count ? "hc-open" : "hc-muted"}"><i class="bi bi-briefcase"></i> ${esc(roles)}</div>
      ${top ? `<ul class="hc-list">${top}</ul>` : ""}
      ${c.distance_km != null ? `<div class="hc-row hc-muted"><i class="bi bi-geo-alt"></i> ${c.distance_km < 1 ? `${Math.round(c.distance_km * 1000)} m` : `${c.distance_km.toFixed(1)} km`} away</div>` : ""}
      <div class="hc-foot">Click for details, directions and reviews</div></div>`;
  }
  const p = item;
  return `<div class="hover-card"><div class="hc-name">${esc(p.name)}</div>
    <div class="hc-muted">${esc([p.category, p.address || p.city_name].filter(Boolean).join(" · "))}</div>
    <div class="hc-row hc-muted">From OpenStreetMap · not on InternConnect yet</div>
    <div class="hc-foot">Click for details and directions</div></div>`;
}

const placePinHtml = (p: { name: string }) => `<div class="map-dot"><i class="bi bi-building"></i></div><div class="map-label">${esc(p.name)}</div>`;

// ------------------------------------------------------------------ explore map

function circlePolygon(c: LatLng, km: number, steps = 72) {
  const coords: [number, number][] = [];
  const dLat = km / 110.574;
  const dLng = km / (111.32 * Math.cos((c.lat * Math.PI) / 180));
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * 2 * Math.PI;
    coords.push([c.lng + dLng * Math.cos(t), c.lat + dLat * Math.sin(t)]);
  }
  return { type: "Feature", geometry: { type: "Polygon", coordinates: [coords] }, properties: {} };
}

/** A useful place near offices (OpenStreetMap): college, coworking, library, hostel or station. */
export type Amenity = { id: number; kind: string; kind_label: string; name: string; address: string; website: string; lat: number; lng: number };
export const AMENITY_STYLE: Record<string, { color: string; icon: string; label: string }> = {
  college: { color: "#6f42c1", icon: "mortarboard-fill", label: "Colleges" },
  coworking: { color: "#0d9488", icon: "laptop", label: "Coworking" },
  library: { color: "#b45309", icon: "book-fill", label: "Libraries" },
  hostel: { color: "#be185d", icon: "house-door-fill", label: "Hostels" },
  station: { color: "#2563eb", icon: "train-front-fill", label: "Stations" },
};

/** A searched place: a pin, plus its outline when OpenStreetMap has one (city / town / village boundary),
 * or an approximate circle of approxKm when it only has a point. */
export type SearchArea = { at: LatLng; label: string; outline: any | null; bbox: [number, number, number, number] | null; pin: boolean; approxKm?: number | null; source?: string;
  /** Outline from the official village / urban-unit tiles under the pin: "village" (any unit, first
   *  choice), "town" (an urban unit, first choice), "city" (an urban unit, only when the server found
   *  no real border) */
  tiles?: "village" | "town" | "city";
  /** the server's answer is in (outline may still be null) */
  checked?: boolean;
  /** the server's outline is only the built-up area, not a border */
  builtup?: boolean };

type HoverTarget = { name: string; at: LatLng; kind: string; local?: string; subtitle?: string; open: () => void; route?: () => void };

/** A place name on the base map (city, town, village...) the user tapped. */
export type MapPlaceLabel = { name: string; kind: string; at: LatLng; local?: string; route?: boolean };

const ADMIN_KIND: Record<string, string> = { state: "state", district: "district", subdistrict: "subdistrict", municipality: "city", ward: "locality" };

/** Recolour one label of a symbol layer (the one under the pointer) blue, like Google Maps. */
function highlightPaint(original: any, cond: any, color: string): any {
  if (original == null) return ["case", cond, color, "#333333"];
  if (Array.isArray(original)) {
    const op = original[0];
    const zoomInput = (i: any) => Array.isArray(i) && i[0] === "zoom";
    // A zoom curve must stay on the outside: recolour each of its outputs instead.
    if (typeof op === "string" && op.startsWith("interpolate") && zoomInput(original[2])) {
      return original.map((v: any, i: number) => (i >= 4 && i % 2 === 0 ? ["case", cond, color, v] : v));
    }
    if (op === "step" && zoomInput(original[1])) {
      return original.map((v: any, i: number) => (i >= 2 && i % 2 === 0 ? ["case", cond, color, v] : v));
    }
    return ["case", cond, color, original];
  }
  if (typeof original === "string") return ["case", cond, color, original];
  return null;  // an old-style function: leave it
}

/** Village borders as vector tiles (Survey of India), from /geo/tiles/villages/. */
export type VillageTiles = { available: boolean; tiles?: string; minzoom?: number; maxzoom?: number; attribution?: string };
const VILLAGE_MIN = 11;   // villages are drawn from this zoom
const VILLAGE_CAT: Record<string, string> = { rural: "Village", urban: "Urban area", "partly urban": "Village (partly urban)" };

function villageCardHtml(p: Record<string, any>) {
  const parts = [p.sd && `${esc(p.sd)} sub-district`, p.d && `${esc(p.d)} district`, p.s && esc(p.s)].filter(Boolean).join(" · ");
  return `<div class="village-card"><div class="vc-kind">${esc(VILLAGE_CAT[p.c] || "Village")}</div>
    <div class="vc-name">${esc(p.n || (p.c === "urban" ? "Urban area" : "Unnamed village"))}</div>
    ${parts ? `<div class="vc-parts">${parts}</div>` : ""}
    ${p.lgd ? `<div class="vc-lgd">LGD code ${esc(String(p.lgd))}</div>` : ""}
    <div class="vc-src">Official border · © Survey of India</div></div>`;
}

export function ExploreMap({ companies, places, selection, onSelect, me, fitKey, route, styleKey, tilt, onViewport, circle, focus, area, streetView = false, onStreetViewDone, follow = null, amenities = [], onAmenity, heatmap = false,
  heatOpacity = 0.75, terrain = false, terrainShade = 0.5, measuring = false, onMeasuringChange, onContext, initialView = null, rememberView = false, startAt = null,
  admin = null, adminOn = true, selectedArea = null, onAreaClick, fitBox = null, villages = null, onPlaceLabel }: {
  companies: MapCompany[];
  places: MapPlace[];
  selection: Selection;
  onSelect: (s: NonNullable<Selection>) => void;
  me: LatLng | null;
  /** change to re-fit the map to the company results (e.g. when filters change) */
  fitKey: string;
  route: Route | null;
  styleKey: MapStyleKey;
  tilt: boolean;
  onViewport: (bbox: [number, number, number, number], zoom: number) => void;
  /** search radius to draw around the chosen origin */
  circle?: { at: LatLng; km: number } | null;
  /** centre the map here (e.g. a chosen city) when there is no radius */
  focus?: LatLng | null;
  /** searched place to mark with a pin and outline */
  area?: SearchArea | null;
  /** street-view mode: the next tap on the map offers street-level photos of that spot */
  streetView?: boolean;
  onStreetViewDone?: () => void;
  /** live navigation: keep the camera on the user, heading up */
  follow?: { at: LatLng; heading: number | null } | null;
  /** nearby colleges, coworking, libraries, hostels, stations in view */
  amenities?: Amenity[];
  onAmenity?: (a: Amenity) => void;
  /** where the open internships and jobs are (weighted by open roles) */
  heatmap?: boolean;
  heatOpacity?: number;
  /** hill shading + 3D relief */
  terrain?: boolean;
  terrainShade?: number;
  /** measuring tool: taps add points; shows length and (optionally) area */
  measuring?: boolean;
  onMeasuringChange?: (on: boolean) => void;
  /** right-click / long-press menu actions handled by the page */
  onContext?: (action: ContextAction, at: LatLng) => void;
  /** start here (and remember the view on this device) instead of fitting all companies */
  initialView?: { lat: number; lng: number; zoom: number } | null;
  /** save the map position on this device as it moves */
  rememberView?: boolean;
  /** fly here once it's known (the user's location when the map opens) */
  startAt?: LatLng | null;
  /** administrative borders loaded so far (GeoJSON features with id, level, name) */
  admin?: any | null;
  /** show borders and let a click pick an area */
  adminOn?: boolean;
  selectedArea?: number | null;
  onAreaClick?: (id: number) => void;
  /** zoom to this box (an area picked from a list); n changes to repeat */
  fitBox?: { box: [number, number, number, number]; n: number } | null;
  /** village borders (vector tiles); null hides them */
  villages?: VillageTiles | null;
  /** a place name on the base map was tapped */
  onPlaceLabel?: (p: MapPlaceLabel) => void;
}) {
  const [status, setStatus] = useState<"loading" | "slow" | "ready" | "failed">("loading");
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const markers = useRef(new Map<string, Marker>());
  const meMarker = useRef<Marker | null>(null);
  const data = useRef<any>({ type: "FeatureCollection", features: [] });
  const routeData = useRef<any>({ type: "FeatureCollection", features: [] });
  const circleData = useRef<any>({ type: "FeatureCollection", features: [] });
  const areaData = useRef<any>({ type: "FeatureCollection", features: [] });
  const areaMarker = useRef<Marker | null>(null);
  const selKey = selection ? `${selection.kind}:${selection.id}` : "";
  const live = useRef({ onSelect, onViewport, selKey, streetView, onStreetViewDone, onAmenity, amenities, heat: heatmap, terrain, terrainShade, measuring, onContext, onMeasuringChange, following: false });
  live.current = { ...live.current, onSelect, onViewport, selKey, streetView, onStreetViewDone, onAmenity, amenities, terrain, terrainShade, measuring, onContext, onMeasuringChange };
  const adminLive = useRef({ on: adminOn, onAreaClick, onPlaceLabel, hover: null as number | null, selected: selectedArea });
  adminLive.current = { ...adminLive.current, on: adminOn, onAreaClick, onPlaceLabel };
  const adminData = useRef<any>({ type: "FeatureCollection", features: [] });
  const villagesRef = useRef<VillageTiles | null>(villages);
  villagesRef.current = villages?.available && villages.tiles ? villages : null;
  const village = useRef({ hover: null as number | null, selected: null as number | null, popup: null as maplibregl.Popup | null, foundFor: "" });
  const labelFeature = useRef<maplibregl.MapGeoJSONFeature | null>(null);
  const hoverLabel = useRef({ layer: "", original: null as any, key: "" });
  const card = useRef({ popup: null as maplibregl.Popup | null, key: "", timer: 0, over: false });
  const byId = useRef(new Map<string, MapCompany | MapPlace>());
  byId.current = new Map<string, MapCompany | MapPlace>([...companies.map((c) => [`company:${c.id}`, c] as const), ...places.map((p) => [`place:${p.id}`, p] as const)]);
  const hover = useRef<maplibregl.Popup | null>(null);
  const [measurePts, setMeasurePts] = useState<LatLng[]>([]);
  const [measureArea, setMeasureArea] = useState(false);
  const measureData = useRef<any>({ type: "FeatureCollection", features: [] });
  const menu = useRef<maplibregl.Popup | null>(null);
  const skipFit = useRef(!!initialView);
  const amenityData = useRef<any>({ type: "FeatureCollection", features: [] });
  const heatData = useRef<any>({ type: "FeatureCollection", features: [] });
  const [center, setCenter] = useState<LatLng>(INDIA_CENTER);
  const svPopup = useRef<maplibregl.Popup | null>(null);

  const setVillageState = (m: MLMap, id: number | null, state: Record<string, boolean>) => {
    if (id != null && m.getSource("villages")) m.setFeatureState({ source: "villages", sourceLayer: "villages", id }, state);
  };
  const addVillageLayers = (m: MLMap) => {
    const v = villagesRef.current;
    if (!v || m.getSource("villages")) return;
    const before = m.getLayer("admin-fill") ? "admin-fill" : undefined;
    m.addSource("villages", { type: "vector", tiles: [v.tiles!], minzoom: v.minzoom ?? 10, maxzoom: v.maxzoom ?? 13,
      attribution: "Borders: © Survey of India · © OpenStreetMap contributors" });
    // Invisible fill to catch the pointer; tinted on hover, red when it's the searched / picked village.
    m.addLayer({ id: "village-fill", type: "fill", source: "villages", "source-layer": "villages", minzoom: VILLAGE_MIN,
      paint: { "fill-color": ["case", ["boolean", ["feature-state", "selected"], false], "#e5383b", "#1a73e8"],
        "fill-opacity": ["case", ["boolean", ["feature-state", "selected"], false], 0.07, ["boolean", ["feature-state", "hover"], false], 0.12, 0] } }, before);
    m.addLayer({ id: "village-line", type: "line", source: "villages", "source-layer": "villages", minzoom: VILLAGE_MIN,
      layout: { "line-join": "round" },
      paint: { "line-color": "#9a8b78", "line-opacity": ["interpolate", ["linear"], ["zoom"], VILLAGE_MIN, 0.45, 14, 0.8],
        "line-width": ["interpolate", ["linear"], ["zoom"], VILLAGE_MIN, 0.5, 16, 1.4] } }, before);
    m.addLayer({ id: "village-line-hover", type: "line", source: "villages", "source-layer": "villages", minzoom: VILLAGE_MIN,
      layout: { "line-join": "round" },
      paint: { "line-color": "#1a73e8", "line-width": ["interpolate", ["linear"], ["zoom"], VILLAGE_MIN, 1.6, 16, 2.6],
        "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.95, 0] } }, before);
    m.addLayer({ id: "village-line-selected", type: "line", source: "villages", "source-layer": "villages", minzoom: VILLAGE_MIN,
      filter: ["==", ["id"], -1], layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": "#d93025", "line-width": ["interpolate", ["linear"], ["zoom"], VILLAGE_MIN, 2, 16, 3.2], "line-dasharray": [3, 2] } }, before);
    m.addLayer({ id: "village-label", type: "symbol", source: "villages", "source-layer": "villages", minzoom: 13, filter: ["has", "n"],
      layout: { "text-field": ["get", "n"], "text-font": ADMIN_FONT, "text-size": ["interpolate", ["linear"], ["zoom"], 13, 10, 16, 12.5],
        "text-max-width": 7, "text-padding": 4 },
      paint: { "text-color": "#7d6e5c", "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.3 } }, before);
    const sel = village.current.selected;
    if (sel != null) { setVillageState(m, sel, { selected: true }); m.setFilter("village-line-selected", ["==", ["id"], sel]); }
  };
  const removeVillageLayers = (m: MLMap) => {
    for (const id of ["village-label", "village-line-selected", "village-line-hover", "village-line", "village-fill"]) if (m.getLayer(id)) m.removeLayer(id);
    if (m.getSource("villages")) m.removeSource("villages");
    village.current.hover = null;
  };
  const selectVillage = (m: MLMap, id: number | null) => {
    const prev = village.current.selected;
    if (prev === id) return;
    setVillageState(m, prev, { selected: false });
    setVillageState(m, id, { selected: true });
    if (m.getLayer("village-line-selected")) m.setFilter("village-line-selected", ["==", ["id"], id ?? -1]);
    village.current.selected = id;
  };

  const addLayers = (m: MLMap) => {
    if (!m.getSource("points")) {
      m.addSource("points", {
        type: "geojson", data: data.current, cluster: true, clusterRadius: 48, clusterMaxZoom: 15,
        clusterProperties: { joined: ["+", ["case", ["==", ["get", "kind"], "company"], 1, 0]] },
      });
      // Invisible layer so the clustered source loads; the visible pins are HTML markers.
      m.addLayer({ id: "points-hit", type: "circle", source: "points", paint: { "circle-radius": 1, "circle-opacity": 0 } });
    }
    if (!m.getSource("admin")) {
      m.addSource("admin", { type: "geojson", data: adminData.current, promoteId: "id",
        attribution: "Borders: © Survey of India · © OpenStreetMap contributors" });
      // Invisible fill to catch the pointer; tinted on hover, red (like a searched place) when selected.
      m.addLayer({ id: "admin-fill", type: "fill", source: "admin",
        paint: { "fill-color": ["case", ["boolean", ["feature-state", "selected"], false], "#e5383b", "#1a73e8"],
          "fill-opacity": ["case", ["boolean", ["feature-state", "selected"], false], 0.07,
            ["boolean", ["feature-state", "hover"], false], 0.12, 0] } });
      for (const lvl of ADMIN_LEVELS) {
        const st = ADMIN_LINE[lvl];
        m.addLayer({ id: `admin-line-${lvl}`, type: "line", source: "admin", minzoom: st.min, filter: ["==", ["get", "level"], lvl],
          layout: { "line-join": "round", "line-cap": st.dash[1] ? "butt" : "round" },
          paint: { "line-color": st.color, "line-width": ["interpolate", ["linear"], ["zoom"], st.min, st.width[0], st.min + 6, st.width[1]],
            ...(st.dash[1] ? { "line-dasharray": st.dash } : {}) } });
      }
      // Blue outline of the area under the pointer.
      m.addLayer({ id: "admin-line-hover", type: "line", source: "admin", layout: { "line-join": "round" },
        paint: { "line-color": "#1a73e8", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1.6, 12, 2.6],
          "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.95, 0] } });
      m.addLayer({ id: "admin-line-selected", type: "line", source: "admin", filter: ["==", ["get", "id"], -1],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#d93025", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 2, 12, 3.2], "line-dasharray": [3, 2] } });
      for (const lvl of ADMIN_LEVELS) {
        const lb = ADMIN_LABEL[lvl];
        m.addLayer({ id: `admin-label-${lvl}`, type: "symbol", source: "admin", minzoom: lb.min, maxzoom: lb.max,
          filter: ["==", ["get", "level"], lvl],
          layout: { "text-field": lb.upper ? ["upcase", ["get", "name"]] : ["get", "name"], "text-font": ADMIN_FONT,
            "text-size": ["interpolate", ["linear"], ["zoom"], lb.min, lb.size[0], lb.max, lb.size[1]],
            "text-letter-spacing": lb.upper ? 0.12 : 0.02, "text-max-width": 8, "text-padding": 6 },
          paint: { "text-color": lvl === "state" ? "#6b7280" : "#7c8490", "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.4 } });
      }
    }
    addVillageLayers(m);
    if (!m.getSource("area")) {
      // Outline of the searched city / town / village, under everything else we draw.
      m.addSource("area", { type: "geojson", data: areaData.current,
        attribution: '<a href="https://github.com/datameet/Municipal_Spatial_Data" target="_blank" rel="noopener">City limits: DataMeet (CC BY 4.0)</a>' });
      // The searched place's area: a red dashed outline over a light red tint.
      m.addLayer({ id: "area-fill", type: "fill", source: "area", paint: { "fill-color": "#e5383b", "fill-opacity": ["case", ["==", ["get", "approx"], 1], 0.03, 0.07] } });
      m.addLayer({ id: "area-line", type: "line", source: "area", layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#d93025", "line-opacity": ["case", ["==", ["get", "approx"], 1], 0.55, 0.95],
          "line-width": ["interpolate", ["linear"], ["zoom"], 6, 1.8, 12, 2.6, 16, 3.2], "line-dasharray": [3, 2] } });
    }
    if (!m.getSource("heat")) {
      // Opportunity heatmap: brighter where more internships and jobs are open.
      m.addSource("heat", { type: "geojson", data: heatData.current });
      m.addLayer({ id: "heat", type: "heatmap", source: "heat", maxzoom: 15, layout: { visibility: live.current.heat ? "visible" : "none" },
        paint: {
          "heatmap-weight": ["interpolate", ["linear"], ["get", "w"], 0, 0.2, 10, 1],
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 4, 0.8, 12, 2],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 4, 18, 12, 40],
          "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], 12, 0.75, 15, 0],
          "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(23,57,109,0)", 0.2, "#7aa2d9", 0.45, "#f6c26b", 0.7, "#f08a24", 1, "#e5383b"],
        } });
    }
    if (!m.getSource("amenities")) {
      m.addSource("amenities", { type: "geojson", data: amenityData.current });
      m.addLayer({ id: "amenities", type: "circle", source: "amenities",
        paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 4, 16, 8], "circle-color": ["get", "color"],
          "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
      m.addLayer({ id: "amenity-labels", type: "symbol", source: "amenities", minzoom: 14.5,
        layout: { "text-field": ["get", "name"], "text-size": 11, "text-offset": [0, 1.1], "text-anchor": "top", "text-optional": true },
        paint: { "text-color": ["get", "color"], "text-halo-color": "#fff", "text-halo-width": 1.5 } });
    }
    if (!m.getSource("radius")) {
      m.addSource("radius", { type: "geojson", data: circleData.current });
      m.addLayer({ id: "radius-fill", type: "fill", source: "radius", paint: { "fill-color": "#17396d", "fill-opacity": 0.06 } });
      m.addLayer({ id: "radius-line", type: "line", source: "radius", paint: { "line-color": "#17396d", "line-width": 2, "line-dasharray": [2, 2] } });
    }
    if (!m.getSource("measure")) {
      m.addSource("measure", { type: "geojson", data: measureData.current });
      m.addLayer({ id: "measure-fill", type: "fill", source: "measure", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#f08a24", "fill-opacity": 0.12 } });
      m.addLayer({ id: "measure-line", type: "line", source: "measure", filter: ["==", ["geometry-type"], "LineString"],
        layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#d9480f", "line-width": 2.5, "line-dasharray": [2, 1.5] } });
      m.addLayer({ id: "measure-points", type: "circle", source: "measure", filter: ["==", ["geometry-type"], "Point"],
        paint: { "circle-radius": 5, "circle-color": "#fff", "circle-stroke-color": "#d9480f", "circle-stroke-width": 2.5 } });
    }
    if (!m.getSource("route")) {
      m.addSource("route", { type: "geojson", data: routeData.current });
      // Alternatives (faded) underneath the chosen route.
      m.addLayer({ id: "route-alt", type: "line", source: "route", filter: ["==", ["get", "alt"], true], layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#8fa6c8", "line-width": 6, "line-opacity": 0.8 } });
      m.addLayer({ id: "route-casing", type: "line", source: "route", filter: ["!=", ["get", "alt"], true], layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#1a56b8", "line-width": 9 } });
      m.addLayer({ id: "route-line", type: "line", source: "route", filter: ["!=", ["get", "alt"], true], layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#4b8bf5", "line-width": 5.5 } });
    }
  };

  const syncMarkers = () => {
    const m = map.current;
    if (!m || !m.getSource("points") || !m.isSourceLoaded("points")) return;
    const seen = new Set<string>();
    for (const f of m.querySourceFeatures("points")) {
      const p = f.properties as any;
      const [lng, lat] = (f.geometry as any).coordinates as [number, number];
      const key = p.cluster ? `cluster:${p.cluster_id}` : p.key;
      if (seen.has(key)) continue;
      seen.add(key);
      if (markers.current.has(key)) continue;
      let node: HTMLElement;
      if (p.cluster) {
        const n = p.point_count as number;
        node = pinEl(`<div class="map-cluster ${p.joined ? "has-joined" : ""}">${n >= 1000 ? `${Math.round(n / 100) / 10}k` : n}</div>`);
        node.addEventListener("click", async () => {
          const z = await (m.getSource("points") as GeoJSONSource).getClusterExpansionZoom(p.cluster_id);
          m.easeTo({ center: [lng, lat], zoom: Math.min(z + 0.3, 17) });
        });
      } else {
        node = pinEl(p.kind === "company" ? companyPinHtml(p) : placePinHtml(p), p.kind === "company" ? "is-company" : "is-place");
        node.setAttribute("role", "button");
        node.setAttribute("tabindex", "0");
        node.setAttribute("aria-label", p.name);
        const pick = (e: Event) => { e.stopPropagation(); live.current.onSelect({ kind: p.kind, id: p.id }); };
        node.addEventListener("click", pick);
        node.addEventListener("keydown", (e) => { if ((e as KeyboardEvent).key === "Enter") pick(e); });
        node.dataset.sel = `${p.kind}:${p.id}`;
        if (node.dataset.sel === live.current.selKey) node.classList.add("active");
        // Mouse over a company: a quick card with its details (devices with a real pointer only).
        if (canHover()) {
          node.addEventListener("mouseenter", () => {
            const item = byId.current.get(`${p.kind}:${p.id}`);
            if (!item || live.current.measuring) return;
            hover.current?.remove();
            hover.current = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "hover-popup", maxWidth: "290px", offset: [0, -48], anchor: "bottom" })
              .setLngLat([lng, lat]).setHTML(hoverCardHtml(item, p.name)).addTo(m);
          });
          node.addEventListener("mouseleave", () => { hover.current?.remove(); hover.current = null; });
          node.addEventListener("click", () => { hover.current?.remove(); hover.current = null; });
        }
      }
      markers.current.set(key, new maplibregl.Marker({ element: node, anchor: p.cluster ? "center" : "bottom" }).setLngLat([lng, lat]).addTo(m));
    }
    for (const [key, mk] of markers.current) {
      if (!seen.has(key)) { mk.remove(); markers.current.delete(key); }
    }
  };

  useEffect(() => {
    const m = createMap(el.current!, { fullscreen: true, style: styleKey,
      ...(initialView ? { center: { lat: initialView.lat, lng: initialView.lng }, zoom: initialView.zoom } : {}) });
    map.current = m;
    setStatus("loading");
    const slow = window.setTimeout(() => setStatus((s) => (s === "loading" ? "slow" : s)), 12000);
    let drawn = false;
    m.once("load", () => { drawn = true; window.clearTimeout(slow); setStatus("ready"); });
    m.on("error", (e: any) => {
      // Style or tile server unreachable before the first draw: say so instead of a blank area.
      // Only before the first draw: a later tile error (e.g. one terrain tile) mustn't hide a working map.
      if (!drawn && !m.loaded() && /style|Failed to fetch|NetworkError/i.test(String(e?.error?.message || ""))) setStatus("failed");
    });
    m.on("style.load", () => { addMajorRoads(m); addLayers(m); applyTerrain(m, live.current.terrain, live.current.terrainShade); syncMarkers(); });
    m.on("click", "amenities", (e) => {
      if (live.current.streetView || live.current.measuring) return;
      const id = e.features?.[0]?.properties?.id;
      const a = live.current.amenities.find((x) => x.id === id);
      if (a) live.current.onAmenity?.(a);
    });
    m.on("mouseenter", "amenities", () => { m.getCanvas().style.cursor = "pointer"; });
    m.on("mouseleave", "amenities", () => { m.getCanvas().style.cursor = ""; });
    // Borders: hover tints the smallest area under the pointer; a click selects it.
    const pickArea = (pt: maplibregl.PointLike) => {
      if (!adminLive.current.on || !m.getLayer("admin-fill")) return null;
      const shown = adminLevelsAt(m.getZoom());
      const hits = m.queryRenderedFeatures(pt, { layers: ["admin-fill"] }).filter((f) => shown.includes(f.properties?.level));
      hits.sort((a, b) => ADMIN_LEVELS.indexOf(b.properties!.level) - ADMIN_LEVELS.indexOf(a.properties!.level));
      return hits[0] || null;
    };
    const setHover = (id: number | null) => {
      const prev = adminLive.current.hover;
      if (prev === id) return;
      if (prev != null && m.getSource("admin")) m.setFeatureState({ source: "admin", id: prev }, { hover: false });
      if (id != null) m.setFeatureState({ source: "admin", id }, { hover: true });
      adminLive.current.hover = id;
    };
    // A place name on the base map (OpenMapTiles "place" layer): tapping it shows that place and its area.
    const LABEL_KIND: Record<string, string> = { country: "country", state: "state", province: "state", city: "city", town: "town", village: "village",
      hamlet: "hamlet", isolated_dwelling: "hamlet", suburb: "suburb", quarter: "quarter", neighbourhood: "neighbourhood" };
    const pickPlaceLabel = (pt: maplibregl.Point): MapPlaceLabel | null => {
      if (!adminLive.current.onPlaceLabel) return null;
      const layers = (m.getStyle()?.layers || []).filter((l: any) => l.type === "symbol" && l["source-layer"] === "place").map((l) => l.id);
      if (!layers.length) return null;
      const box: [maplibregl.PointLike, maplibregl.PointLike] = [[pt.x - 6, pt.y - 6], [pt.x + 6, pt.y + 6]];
      for (const f of m.queryRenderedFeatures(box, { layers })) {
        const p: any = f.properties || {};
        const kind = LABEL_KIND[p.class];
        const name = p["name:en"] || p.name_en || p["name:latin"] || p.name;
        if (!kind || !name || f.geometry.type !== "Point") continue;
        const [lng, lat] = (f.geometry as any).coordinates;
        const local = [p["name:gu"], p["name:hi"], p.name].find((n) => n && n !== name);
        labelFeature.current = f;
        return { name, kind, at: { lat, lng }, local };
      }
      return null;
    };
    // Blue name under the pointer, and after a moment a card about the place (photo, what it is).
    const setLabelHover = (f: maplibregl.MapGeoJSONFeature | null, target: HoverTarget | null) => {
      const h = hoverLabel.current;
      const key = f ? `${f.layer.id}|${f.id ?? ""}|${(f.properties as any)?.name ?? ""}` : "";
      if (h.key === key) return;
      if (h.layer) { try { m.setPaintProperty(h.layer, "text-color", h.original); } catch { /* style changed */ } }
      h.layer = ""; h.key = key;
      if (f) {
        const cond = f.id != null ? ["==", ["id"], f.id] : ["==", ["get", "name"], (f.properties as any)?.name ?? ""];
        const original = m.getPaintProperty(f.layer.id, "text-color");
        const next = highlightPaint(original, cond, "#1a73e8");
        if (next) { try { m.setPaintProperty(f.layer.id, "text-color", next); h.layer = f.layer.id; h.original = original; } catch { /* leave it */ } }
      }
      hoverCard(target);
    };
    const hoverCard = (t: HoverTarget | null) => {
      const c = card.current;
      clearTimeout(c.timer);
      if (!t) {
        c.timer = window.setTimeout(() => { if (!c.over) { c.popup?.remove(); c.popup = null; c.key = ""; } }, 250);
        return;
      }
      const key = `${t.name}|${t.at.lat.toFixed(3)},${t.at.lng.toFixed(3)}`;
      if (c.key === key && c.popup) return;
      c.timer = window.setTimeout(() => {
        c.popup?.remove();
        c.key = key; c.over = false;
        const el = document.createElement("div");
        el.className = "place-hover";
        el.innerHTML = `<div class="ph-body"><div class="ph-name">${esc(t.name)}${t.local ? ` <span>${esc(t.local)}</span>` : ""}</div>
          <div class="ph-skel"><i></i><i></i><i></i></div></div>`;
        el.addEventListener("mouseenter", () => { c.over = true; clearTimeout(c.timer); });
        el.addEventListener("mouseleave", () => { c.over = false; hoverCard(null); });
        c.popup = new maplibregl.Popup({ closeButton: false, closeOnClick: true, offset: 14, anchor: "bottom", maxWidth: "260px", className: "place-hover-popup" })
          .setLngLat([t.at.lng, t.at.lat]).setDOMContent(el).addTo(m);
        placeInfo(t.name, t.at, t.kind).then((info) => {
          if (c.key !== key) return;
          const sub = info?.description ? info.description.replace(/^./, (x) => x.toUpperCase()) : t.subtitle || "";
          el.innerHTML = `${info?.image ? `<div class="ph-photo" style="background-image:url('${encodeURI(info.image)}')">
              <div class="ph-cap"><b>${esc(t.name)}</b>${sub ? `<span>${esc(sub)}</span>` : ""}</div></div>`
            : `<div class="ph-body"><div class="ph-name">${esc(t.name)}${t.local ? ` <span>${esc(t.local)}</span>` : ""}</div>${sub ? `<div class="ph-sub">${esc(sub)}</div>` : ""}</div>`}
            <div class="ph-foot"><button type="button" class="ph-view">View details</button>
              <button type="button" class="ph-dir" aria-label="Directions to ${esc(t.name)}" title="Directions"><i class="bi bi-sign-turn-right-fill"></i></button></div>`;
          el.querySelector(".ph-view")?.addEventListener("click", () => { c.popup?.remove(); c.popup = null; c.key = ""; t.open(); });
          el.querySelector(".ph-dir")?.addEventListener("click", () => { c.popup?.remove(); c.popup = null; c.key = ""; (t.route || t.open)(); });
        });
      }, 350);
    };
    // A name we draw ourselves: state / district / taluka / city-limit labels, village labels.
    const pickNameLabel = (pt: maplibregl.Point) => {
      if (!adminLive.current.on) return null;
      const layers = (m.getStyle()?.layers || []).map((l) => l.id).filter((id) => id.startsWith("admin-label-") || id === "village-label");
      if (!layers.length) return null;
      const box: [maplibregl.PointLike, maplibregl.PointLike] = [[pt.x - 4, pt.y - 4], [pt.x + 4, pt.y + 4]];
      return m.queryRenderedFeatures(box, { layers })[0] || null;
    };
    // Villages (finest level, from VILLAGE_MIN): used unless a city limit or ward is under the pointer.
    const pickVillage = (pt: maplibregl.PointLike, areaHit: maplibregl.MapGeoJSONFeature | null) => {
      if (!adminLive.current.on || !m.getLayer("village-fill") || m.getZoom() < VILLAGE_MIN) return null;
      if (areaHit && ["municipality", "ward"].includes(areaHit.properties?.level)) return null;
      return m.queryRenderedFeatures(pt, { layers: ["village-fill"] })[0] || null;
    };
    const setVillageHover = (id: number | null) => {
      const prev = village.current.hover;
      if (prev === id) return;
      setVillageState(m, prev, { hover: false });
      setVillageState(m, id, { hover: true });
      village.current.hover = id;
    };
    m.on("mousemove", (e) => {
      if (!canHover() || live.current.measuring || live.current.streetView || live.current.following) { setHover(null); setVillageHover(null); m.getCanvas().style.cursor = ""; return; }
      if (m.queryRenderedFeatures(e.point, { layers: ["amenities"] }).length) { setHover(null); setVillageHover(null); return; }
      // Like Google Maps: areas aren't highlighted under the pointer; a name you can click (state,
      // district, city, town, village...) turns the pointer into a hand.
      const label = pickPlaceLabel(e.point);
      const named = label ? null : pickNameLabel(e.point);
      m.getCanvas().style.cursor = label || named ? "pointer" : "";
      if (label) {
        setLabelHover(labelFeature.current, { ...label, open: () => adminLive.current.onPlaceLabel?.(label),
          route: () => adminLive.current.onPlaceLabel?.({ ...label, route: true }) });
      } else if (named && named.id != null) {
        const p: any = named.properties || {};
        const isVillage = named.layer.id === "village-label";
        const at = { lat: e.lngLat.lat, lng: e.lngLat.lng };
        setLabelHover(named, {
          name: isVillage ? p.n : p.name, at, kind: isVillage ? "village" : ADMIN_KIND[p.level] || "",
          subtitle: isVillage ? [p.sd && `${p.sd} sub-district`, p.d, p.s].filter(Boolean).join(", ") : "",
          open: () => {
            if (isVillage) {
              village.current.popup?.remove();
              selectVillage(m, Number(named.id));
              village.current.popup = new maplibregl.Popup({ closeButton: true, maxWidth: "270px", className: "village-popup" })
                .setLngLat([at.lng, at.lat]).setHTML(villageCardHtml(p)).addTo(m);
            } else adminLive.current.onAreaClick?.(Number(named.id));
          },
        });
      } else setLabelHover(null, null);
    });
    m.getCanvas().addEventListener("mouseleave", () => { setHover(null); setVillageHover(null); setLabelHover(null, null); m.getCanvas().style.cursor = ""; });
    m.on("movestart", () => { setLabelHover(null, null); });
    m.on("moveend", () => { const c = m.getCenter(); setCenter({ lat: c.lat, lng: c.lng }); });
    const showStreetView = (ll: maplibregl.LngLat) => {
      const u = streetViewUrls({ lat: ll.lat, lng: ll.lng });
      svPopup.current?.remove();
      svPopup.current = new maplibregl.Popup({ closeButton: true, maxWidth: "260px", className: "sv-popup" })
        .setLngLat(ll)
        .setHTML(`<div class="fw-semibold mb-2"><i class="bi bi-person-walking me-1"></i>Street view here</div>
          <a class="btn btn-primary btn-sm w-100 mb-2" href="${u.google}" target="_blank" rel="noopener noreferrer">Open Google Street View</a>
          <a class="btn btn-outline-primary btn-sm w-100" href="${u.mapillary}" target="_blank" rel="noopener noreferrer">Open Mapillary photos</a>
          <div class="small text-muted mt-2">Opens in a new tab. Some streets have no photos yet.</div>`)
        .addTo(m);
    };
    m.on("click", (e) => {
      menu.current?.remove();
      if (live.current.measuring) {
        setMeasurePts((pts) => [...pts, { lat: e.lngLat.lat, lng: e.lngLat.lng }]);
        return;
      }
      if (!live.current.streetView) {
        if (live.current.following || m.queryRenderedFeatures(e.point, { layers: ["amenities"] }).length) return;
        // Our own border names (states, districts, talukas, villages): that area.
        const named = pickNameLabel(e.point);
        if (named?.layer.id === "village-label" && named.id != null) {
          village.current.popup?.remove();
          selectVillage(m, Number(named.id));
          village.current.popup = new maplibregl.Popup({ closeButton: true, maxWidth: "270px", className: "village-popup" })
            .setLngLat(e.lngLat).setHTML(villageCardHtml(named.properties || {})).addTo(m);
          return;
        }
        if (named && named.id != null) {
          village.current.popup?.remove();
          adminLive.current.onAreaClick?.(Number(named.id));
          return;
        }
        const label = pickPlaceLabel(e.point);
        if (label) {
          village.current.popup?.remove();
          adminLive.current.onPlaceLabel?.(label);
          return;
        }
        const hit = pickArea(e.point);
        const v = pickVillage(e.point, hit);
        village.current.popup?.remove();
        if (v && v.id != null) {
          selectVillage(m, Number(v.id));
          village.current.popup = new maplibregl.Popup({ closeButton: true, maxWidth: "270px", className: "village-popup" })
            .setLngLat(e.lngLat).setHTML(villageCardHtml(v.properties || {})).addTo(m);
          village.current.popup.on("close", () => { if (village.current.selected === Number(v.id)) selectVillage(m, null); });
          return;
        }
        if (hit && hit.id != null) adminLive.current.onAreaClick?.(Number(hit.id));
        return;
      }
      showStreetView(e.lngLat);
      live.current.onStreetViewDone?.();
    });
    // Right-click (or long-press on a phone): what's here, directions, measure, copy, share, street view.
    const openMenu = (ll: maplibregl.LngLat) => {
      if (live.current.following || live.current.measuring) return;
      const at = { lat: ll.lat, lng: ll.lng };
      menu.current?.remove();
      const html = `<div class="map-ctx" role="menu" aria-label="Options for this spot">
        <div class="map-ctx-coords">${fmtCoords(at)}</div>
        ${CONTEXT_ITEMS.map(([act, icon, label]) => `<button type="button" role="menuitem" data-act="${act}"><i class="bi bi-${icon}"></i>${label}</button>`).join("")}
      </div>`;
      const pop = new maplibregl.Popup({ closeButton: false, maxWidth: "250px", className: "ctx-popup", offset: 4 }).setLngLat(ll).setHTML(html).addTo(m);
      menu.current = pop;
      pop.getElement().querySelectorAll<HTMLButtonElement>("button[data-act]").forEach((b) => b.addEventListener("click", () => {
        const act = b.dataset.act!;
        pop.remove();
        if (act === "measure") { setMeasurePts([at]); live.current.onMeasuringChange?.(true); }
        else if (act === "streetview") showStreetView(ll);
        else live.current.onContext?.(act as ContextAction, at);
      }));
      pop.getElement().querySelector<HTMLButtonElement>("button")?.focus();
    };
    m.on("contextmenu", (e) => { e.preventDefault(); openMenu(e.lngLat); });
    let press: number | undefined;
    m.on("touchstart", (e) => {
      window.clearTimeout(press);
      if (e.originalEvent.touches.length !== 1) return;
      const ll = e.lngLat;
      press = window.setTimeout(() => openMenu(ll), 650);
    });
    (["touchend", "touchcancel", "movestart", "zoomstart"] as const).forEach((ev) => m.on(ev, () => window.clearTimeout(press)));
    m.on("data", (e: any) => { if (e.sourceId === "points" && e.isSourceLoaded) syncMarkers(); });
    m.on("moveend", () => {
      syncMarkers();
      if (rememberView && !live.current.following) {
        const c = m.getCenter();
        try { localStorage.setItem(VIEW_KEY, JSON.stringify({ lat: +c.lat.toFixed(5), lng: +c.lng.toFixed(5), zoom: +m.getZoom().toFixed(2) })); } catch { /* private mode */ }
      }
      el.current?.classList.toggle("show-labels", m.getZoom() >= 14.5);
      const b = m.getBounds();
      live.current.onViewport([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], m.getZoom());
    });
    const ro = new ResizeObserver(() => m.resize());
    ro.observe(el.current!);
    return () => { window.clearTimeout(slow); window.clearTimeout(press); ro.disconnect(); markers.current.clear(); m.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    data.current = {
      type: "FeatureCollection",
      features: [
        ...companies.flatMap((c) => [
          { type: "Feature", geometry: { type: "Point", coordinates: [c.location.lng, c.location.lat] },
            properties: { kind: "company", key: `company:${c.id}`, id: c.id, name: c.name, logo: c.logo || "", open_count: c.open_count } },
          ...(c.branches || []).map((b) => ({ type: "Feature", geometry: { type: "Point", coordinates: [b.location.lng, b.location.lat] },
            properties: { kind: "company", key: `company:${c.id}:${b.id}`, id: c.id, name: `${c.name} · ${b.name}`, logo: c.logo || "", open_count: 0 } })),
        ]),
        ...places.map((p) => ({ type: "Feature", geometry: { type: "Point", coordinates: [p.location.lng, p.location.lat] },
          properties: { kind: "place", key: `place:${p.id}`, id: p.id, name: p.name } })),
      ],
    };
    const src = map.current?.getSource("points") as GeoJSONSource | undefined;
    if (src) {
      markers.current.forEach((mk) => mk.remove());
      markers.current.clear();
      src.setData(data.current);
    }
  }, [companies, places]);

  useEffect(() => {
    const m = map.current;
    if (!m) return;
    // The official village border already outlines this search: keep it, don't swap in the server's.
    const villageShown = !!area?.tiles && village.current.foundFor === `${area.at.lat},${area.at.lng}`;
    const approx = area && !area.outline && area.approxKm ? circlePolygon(area.at, area.approxKm) : null;
    areaData.current = { type: "FeatureCollection", features: villageShown ? [] : area?.outline ? [{ type: "Feature", geometry: area.outline, properties: { approx: 0 } }]
      : approx ? [{ ...approx, properties: { approx: 1 } }] : [] };
    (m.getSource("area") as GeoJSONSource | undefined)?.setData(areaData.current);
    areaMarker.current?.remove();
    areaMarker.current = null;
    if (!area) return;
    if (area.pin) {
      const pin = pinEl(`<div class="map-search-pin" role="img" aria-label="${esc(area.label)}"><i class="bi bi-geo-alt-fill"></i></div>`, "is-search");
      areaMarker.current = new maplibregl.Marker({ element: pin, anchor: "bottom" }).setLngLat([area.at.lng, area.at.lat]).addTo(m);
    }
    let box = villageShown ? null : area.bbox;
    if (!box && approx) {
      const b = new maplibregl.LngLatBounds();
      (approx.geometry.coordinates[0] as [number, number][]).forEach((pt) => b.extend(pt));
      box = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    }
    if (box && !circle) {
      const [w, s_, e, n] = box;
      m.fitBounds([[w, s_], [e, n]], { padding: isMobile() ? { top: 150, bottom: 110, left: 24, right: 24 } : 60, maxZoom: 15, duration: 700, bearing: 0 });
    }
  }, [area?.at.lat, area?.at.lng, area?.outline, area?.approxKm]); // eslint-disable-line react-hooks/exhaustive-deps

  // Village borders on / off (they arrive after the map is up).
  useEffect(() => {
    const m = map.current;
    if (!m || !m.getSource("admin")) return;
    if (villagesRef.current) addVillageLayers(m); else removeVillageLayers(m);
  }, [villages?.tiles, villages?.available]); // eslint-disable-line react-hooks/exhaustive-deps

  // A searched village: outline it with the official border under the pin (once the map has
  // arrived there and the tiles are in), in place of the server's outline.
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    // Already outlined for this place (the server's answer came in later): keep it.
    if (area?.tiles && village.current.foundFor === `${area.at.lat},${area.at.lng}` && village.current.selected != null) return;
    if (village.current.selected != null) selectVillage(m, null);
    village.current.foundFor = "";
    if (!area?.tiles || !villagesRef.current) return;
    // A city: only when the server found no real border (the built-up area doesn't count).
    if (area.tiles === "city" && !(area.checked && (!area.outline || area.builtup))) return;
    const urbanOnly = area.tiles !== "village";
    const at = area.at;
    let done = false;
    const tryFind = () => {
      if (done || m.getZoom() < VILLAGE_MIN || !m.getLayer("village-fill")) return;
      const hit = m.queryRenderedFeatures(m.project([at.lng, at.lat]), { layers: ["village-fill"] })[0];
      if (!hit || hit.id == null) return;
      if (urbanOnly && !["urban", "partly urban"].includes(hit.properties?.c)) { done = true; return; }  // keep the server's outline
      done = true;
      village.current.foundFor = `${at.lat},${at.lng}`;
      selectVillage(m, Number(hit.id));
      areaData.current = { type: "FeatureCollection", features: [] };
      (m.getSource("area") as GeoJSONSource | undefined)?.setData(areaData.current);
      // Frame the whole village: its pieces can sit in several tiles.
      const b = new maplibregl.LngLatBounds();
      for (const f of m.querySourceFeatures("villages", { sourceLayer: "villages", filter: ["==", ["id"], hit.id] })) {
        const g: any = f.geometry;
        const rings = g.type === "Polygon" ? g.coordinates : g.type === "MultiPolygon" ? g.coordinates.flat() : [];
        for (const ring of rings) for (const pt of ring) b.extend(pt as [number, number]);
      }
      if (!b.isEmpty()) m.fitBounds(b, { padding: isMobile() ? { top: 150, bottom: 110, left: 24, right: 24 } : 60, maxZoom: 15, duration: 600 });
    };
    // Far out: go close enough for village borders to show.
    const nudge = window.setTimeout(() => { if (!done && m.getZoom() < VILLAGE_MIN && !m.isMoving()) m.easeTo({ center: [at.lng, at.lat], zoom: 13.5, duration: 700 }); }, 1500);
    m.on("idle", tryFind);
    if (!m.isMoving()) tryFind();  // the map may be idle already (it won't fire again)
    const stop = window.setTimeout(() => m.off("idle", tryFind), 30000);
    return () => { done = true; m.off("idle", tryFind); clearTimeout(stop); clearTimeout(nudge); };
  }, [area?.at.lat, area?.at.lng, area?.tiles, area?.checked, villages?.tiles]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    circleData.current = { type: "FeatureCollection", features: circle ? [circlePolygon(circle.at, circle.km)] : [] };
    (map.current?.getSource("radius") as GeoJSONSource | undefined)?.setData(circleData.current);
  }, [circle?.at.lat, circle?.at.lng, circle?.km]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current!;
    if (circle) {
      const ring = (circlePolygon(circle.at, circle.km).geometry.coordinates[0]) as [number, number][];
      const b = new maplibregl.LngLatBounds();
      ring.forEach((pt) => b.extend(pt));
      m.fitBounds(b, { padding: isMobile() ? { top: 150, bottom: 110, left: 20, right: 20 } : 40, duration: 600, bearing: 0 });
      return;
    }
    if (focus) {
      m.easeTo({ center: [focus.lng, focus.lat], zoom: 11.5, bearing: 0, duration: 700 });
      return;
    }
    if (skipFit.current) {
      // Restored the last map position: don't jump away from it when the first results arrive.
      if (companies.length) skipFit.current = false;
      return;
    }
    if (!companies.length) return;
    const b = new maplibregl.LngLatBounds();
    companies.forEach((c) => b.extend([c.location.lng, c.location.lat]));
    if (me) b.extend([me.lng, me.lat]);
    m.fitBounds(b, { padding: isMobile() ? { top: 150, bottom: 110, left: 30, right: 30 } : 70, maxZoom: 13, duration: 600, bearing: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitKey]);

  useEffect(() => {
    markers.current.forEach((mk) => mk.getElement().classList.toggle("active", mk.getElement().dataset.sel === selKey));
    if (!selection || route) return;
    const item = selection.kind === "company" ? companies.find((c) => c.id === selection.id) : places.find((p) => p.id === selection.id);
    if (!item) return;
    const m = map.current!;
    // A searched city / town / state: its outline frames the view once it's in (like Google Maps,
    // the whole place shows), so don't dive into street level here.
    const isArea = !!area && Math.abs(area.at.lat - item.location.lat) < 1e-6 && Math.abs(area.at.lng - item.location.lng) < 1e-6
      && (!!area.tiles || !!area.outline || area.pin === false);
    if (isArea && area?.bbox) return;
    m.easeTo({
      center: [item.location.lng, item.location.lat],
      zoom: isArea ? Math.max(m.getZoom(), 10) : Math.max(m.getZoom(), item.location.precise ? 15.5 : 11),
      padding: isMobile() ? { top: 110, bottom: m.getContainer().clientHeight * 0.55, left: 0, right: 0 } : { top: 0, bottom: 0, left: 0, right: 0 },
      duration: 700,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selKey]);

  useEffect(() => {
    routeData.current = route
      ? { type: "FeatureCollection", features: [
          ...(route.alternatives || []).map((a) => ({ type: "Feature" as const, geometry: a.geometry, properties: { alt: true } })),
          { type: "Feature", geometry: route.geometry, properties: { alt: false } },
        ] }
      : { type: "FeatureCollection", features: [] };
    const m = map.current!;
    (m.getSource("route") as GeoJSONSource | undefined)?.setData(routeData.current);
    if (route) {
      const b = new maplibregl.LngLatBounds();
      route.geometry.coordinates.forEach((c) => b.extend(c));
      m.fitBounds(b, { padding: isMobile() ? { top: 120, bottom: m.getContainer().clientHeight * 0.5, left: 40, right: 40 } : 80, duration: 700 });
    }
  }, [route]);

  useEffect(() => {
    meMarker.current?.remove();
    meMarker.current = me ? new maplibregl.Marker({ element: pinEl('<div class="map-me" aria-label="You are here"></div>') }).setLngLat([me.lng, me.lat]).addTo(map.current!) : null;
  }, [me]);

  const firstStyle = useRef(true);
  useEffect(() => {
    if (firstStyle.current) { firstStyle.current = false; return; }
    map.current?.setStyle(styleFor(styleKey) as any, { diff: false });
  }, [styleKey]);

  useEffect(() => {
    el.current?.classList.toggle("street-view-mode", streetView);
  }, [streetView]);

  useEffect(() => {
    amenityData.current = { type: "FeatureCollection", features: amenities.map((a) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [a.lng, a.lat] },
      properties: { id: a.id, name: a.name, color: AMENITY_STYLE[a.kind]?.color || "#555" } })) };
    (map.current?.getSource("amenities") as GeoJSONSource | undefined)?.setData(amenityData.current);
  }, [amenities]);

  useEffect(() => {
    heatData.current = { type: "FeatureCollection", features: companies.filter((c) => c.open_count > 0).flatMap((c) => [
      { type: "Feature", geometry: { type: "Point", coordinates: [c.location.lng, c.location.lat] }, properties: { w: c.open_count } },
    ]) };
    (map.current?.getSource("heat") as GeoJSONSource | undefined)?.setData(heatData.current);
  }, [companies]);

  useEffect(() => {
    live.current.heat = heatmap;
    if (map.current?.getLayer("heat")) map.current.setLayoutProperty("heat", "visibility", heatmap ? "visible" : "none");
  }, [heatmap]);

  const following = useRef(false);
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    el.current?.classList.toggle("navigating", !!follow);
    if (!follow) {
      if (following.current) m.easeTo({ pitch: 0, bearing: 0, duration: 600 });
      following.current = false;
      live.current.following = false;
      return;
    }
    following.current = true;
    live.current.following = true;
    m.easeTo({
      center: [follow.at.lng, follow.at.lat], zoom: Math.max(m.getZoom(), 16.5), pitch: 50,
      bearing: follow.heading ?? m.getBearing(), duration: 900,
      padding: isMobile() ? { top: 0, bottom: m.getContainer().clientHeight * 0.35, left: 0, right: 0 } : { top: 0, bottom: 0, left: 0, right: 0 },
    });
    // Arrow on the "you are here" dot pointing where the user is heading.
    const dot = meMarker.current?.getElement().querySelector<HTMLElement>(".map-me");
    if (dot) { dot.classList.toggle("has-heading", follow.heading !== null); dot.style.setProperty("--heading", `${follow.heading ?? 0}deg`); }
  }, [follow?.at.lat, follow?.at.lng, follow?.heading, !!follow]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    map.current?.easeTo({ pitch: tilt ? 60 : 0, bearing: tilt ? -17 : 0, duration: 800 });
  }, [tilt]);

  useEffect(() => {
    const m = map.current;
    if (m) applyTerrain(m, terrain, terrainShade);
  }, [terrain, terrainShade]);

  useEffect(() => {
    adminData.current = adminOn && admin ? admin : { type: "FeatureCollection", features: [] };
    const src = map.current?.getSource("admin") as GeoJSONSource | undefined;
    src?.setData(adminData.current);
    // Feature state is lost when data is replaced: restore the selection.
    const sel = adminLive.current.selected;
    if (src && sel != null) map.current!.setFeatureState({ source: "admin", id: sel }, { selected: true });
  }, [admin, adminOn]);

  useEffect(() => {
    if (!fitBox || !map.current) return;
    const [w, s_, e, n] = fitBox.box;
    skipFit.current = true;
    map.current.fitBounds([[w, s_], [e, n]], { padding: isMobile() ? { top: 140, bottom: 120, left: 24, right: 24 } : 50, maxZoom: 14, duration: 800 });
  }, [fitBox?.n]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current;
    const prev = adminLive.current.selected;
    if (m?.getSource("admin")) {
      if (prev != null) m.setFeatureState({ source: "admin", id: prev }, { selected: false });
      if (selectedArea != null) m.setFeatureState({ source: "admin", id: selectedArea }, { selected: true });
      if (m.getLayer("admin-line-selected")) m.setFilter("admin-line-selected", ["==", ["get", "id"], selectedArea ?? -1]);
    }
    adminLive.current.selected = selectedArea;
  }, [selectedArea]);

  useEffect(() => {
    const m = map.current;
    if (!m || !startAt || following.current) return;
    skipFit.current = true;  // stay on the user's location when companies load
    m.flyTo({ center: [startAt.lng, startAt.lat], zoom: Math.max(m.getZoom(), 12.5), duration: 1200, essential: true });
  }, [startAt?.lat, startAt?.lng]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (map.current?.getLayer("heat")) map.current.setPaintProperty("heat", "heatmap-opacity", ["interpolate", ["linear"], ["zoom"], 12, heatOpacity, 15, 0]);
  }, [heatOpacity]);

  useEffect(() => {
    el.current?.classList.toggle("measuring", measuring);
    if (!measuring) { setMeasurePts([]); setMeasureArea(false); }
    else menu.current?.remove();
  }, [measuring]);

  useEffect(() => {
    const pts = measurePts.map((p) => [p.lng, p.lat]);
    const closed = measureArea && pts.length >= 3;
    measureData.current = { type: "FeatureCollection", features: [
      ...(closed ? [{ type: "Feature", geometry: { type: "Polygon", coordinates: [[...pts, pts[0]]] }, properties: {} }] : []),
      ...(pts.length >= 2 ? [{ type: "Feature", geometry: { type: "LineString", coordinates: closed ? [...pts, pts[0]] : pts }, properties: {} }] : []),
      ...pts.map((c) => ({ type: "Feature", geometry: { type: "Point", coordinates: c }, properties: {} })),
    ] };
    (map.current?.getSource("measure") as GeoJSONSource | undefined)?.setData(measureData.current);
  }, [measurePts, measureArea]);

  const measureKm = measureArea && measurePts.length >= 3 ? pathKm([...measurePts, measurePts[0]]) : pathKm(measurePts);

  return (
    <>
      <div ref={el} className="map-canvas" role="region" aria-label="Map of companies" />
      {measuring && (
        <div className="map-measure" role="region" aria-label="Measure distance" aria-live="polite">
          <div className="d-flex align-items-center gap-2 mb-1">
            <i className="bi bi-rulers text-warning" aria-hidden="true" />
            <b className="flex-grow-1">{measurePts.length < 2 ? (measurePts.length ? "Tap the next point" : "Tap the map to start measuring") : fmtLength(measureKm)}</b>
            <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => onMeasuringChange?.(false)} aria-label="Stop measuring"><i className="bi bi-x-lg" /></button>
          </div>
          {measureArea && measurePts.length >= 3 && <div className="small mb-1">Area: <b>{fmtArea(polygonAreaKm2(measurePts))}</b> · perimeter {fmtLength(measureKm)}</div>}
          {measurePts.length >= 2 && !measureArea && <div className="small text-muted mb-1">{measurePts.length} points · straight-line distance</div>}
          <div className="d-flex flex-wrap gap-1">
            <button type="button" className="btn btn-sm btn-outline-secondary" disabled={!measurePts.length} onClick={() => setMeasurePts((p) => p.slice(0, -1))}><i className="bi bi-arrow-counterclockwise me-1" />Undo</button>
            <button type="button" className="btn btn-sm btn-outline-secondary" disabled={!measurePts.length} onClick={() => setMeasurePts([])}>Clear</button>
            <button type="button" className={`btn btn-sm ${measureArea ? "btn-primary" : "btn-outline-primary"}`} aria-pressed={measureArea} onClick={() => setMeasureArea(!measureArea)}>
              <i className="bi bi-pentagon me-1" />Area</button>
          </div>
        </div>
      )}
      {status === "ready" && (
        <button type="button" className="map-coords" title="Map centre: click to copy"
          onClick={() => { navigator.clipboard?.writeText(`${center.lat.toFixed(5)}, ${center.lng.toFixed(5)}`).catch(() => { /* ignore */ }); }}>
          <i className="bi bi-crosshair2 me-1" aria-hidden="true" />{center.lat.toFixed(5)}, {center.lng.toFixed(5)}
          <span className="visually-hidden"> (map centre, click to copy)</span>
        </button>
      )}
      {status !== "ready" && (
        <div className="map-loading" role="status" aria-live="polite">
          {status === "failed" ? (
            <>
              <i className="bi bi-wifi-off fs-3 d-block mb-2" />
              <div className="fw-semibold">The map couldn't load</div>
              <div className="small text-muted mb-2">Check your connection. The company list still works.</div>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => window.location.reload()}>Try again</button>
            </>
          ) : (
            <>
              <span className="spinner-border spinner-border-sm me-2" />Loading map…
              {status === "slow" && <div className="small text-muted mt-2">The map server is slow right now – hang on a few more seconds.</div>}
            </>
          )}
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ single company

export function CompanyPinMap({ company, height = 220 }: { company: { name: string; logo: string | null; location: MapLocation }; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const { lat, lng, precise } = company.location;
    const m = createMap(el.current!, { center: { lat, lng }, zoom: precise ? 15.5 : 11, cooperative: true });
    const node = precise ? pinEl(companyPinHtml(company), "is-company active") : pinEl('<div class="map-area"></div>');
    new maplibregl.Marker({ element: node, anchor: precise ? "bottom" : "center" }).setLngLat([lng, lat]).addTo(m);
    return () => { m.remove(); };
  }, [company]);
  return <div ref={el} className="map-canvas rounded-3" style={{ height }} role="img" aria-label={`Map showing ${company.name}`} />;
}

// ------------------------------------------------------------------ pin picker (company profile)

export function PinPicker({ value, center, onChange }: { value: LatLng | null; center: LatLng | null; onChange: (v: LatLng) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const marker = useRef<Marker | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const round = (n: number) => +n.toFixed(6);

  useEffect(() => {
    const start = value || center;
    const m = createMap(el.current!, { center: start || undefined, zoom: value ? 16 : start ? 12 : 4.2, cooperative: true });
    m.on("click", (e) => onChangeRef.current({ lat: round(e.lngLat.lat), lng: round(e.lngLat.lng) }));
    map.current = m;
    return () => { m.remove(); map.current = null; marker.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const m = map.current!;
    if (!value) { marker.current?.remove(); marker.current = null; return; }
    if (!marker.current) {
      marker.current = new maplibregl.Marker({ element: pinEl('<div class="map-pin"><i class="bi bi-building"></i></div>', "is-company active"), draggable: true, anchor: "bottom" })
        .setLngLat([value.lng, value.lat]).addTo(m);
      marker.current.on("dragend", () => {
        const p = marker.current!.getLngLat();
        onChangeRef.current({ lat: round(p.lat), lng: round(p.lng) });
      });
    } else {
      marker.current.setLngLat([value.lng, value.lat]);
    }
    if (!m.getBounds().contains([value.lng, value.lat])) m.easeTo({ center: [value.lng, value.lat], zoom: Math.max(m.getZoom(), 16) });
  }, [value]);

  useEffect(() => {
    if (!value && center && map.current) map.current.easeTo({ center: [center.lng, center.lat], zoom: 12 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center?.lat, center?.lng]);

  return <div ref={el} className="map-canvas rounded-3 pin-picker" style={{ height: 320 }} role="application" aria-label="Click the map to place your office pin" />;
}
