// Vector maps (MapLibre GL). This module is code-split: only pages that show a map load it.
import maplibregl, { type GeoJSONSource, type Map as MLMap, type Marker } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import { mediaUrl } from "../lib/api";
import { initials } from "../lib/format";
import { INDIA_CENTER, styleFor, type LatLng, type MapCompany, type MapLocation, type MapPlace, type MapStyleKey, type Route, type Selection } from "../lib/maps";

const esc = (s: string) => s.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]!);
const isMobile = () => window.innerWidth < 992;

function createMap(el: HTMLElement, opts: { style?: MapStyleKey; center?: LatLng; zoom?: number; cooperative?: boolean; fullscreen?: boolean } = {}) {
  const c = opts.center || INDIA_CENTER;
  const map = new maplibregl.Map({
    container: el,
    style: styleFor(opts.style || "streets") as any,
    center: [c.lng, c.lat],
    zoom: opts.zoom ?? 4.2,
    maxPitch: 70,
    attributionControl: { compact: true },
    cooperativeGestures: opts.cooperative,
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");
  map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
  if (opts.fullscreen) map.addControl(new maplibregl.FullscreenControl(), "bottom-right");
  return map;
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

export function ExploreMap({ companies, places, selection, onSelect, me, fitKey, route, styleKey, tilt, onViewport, circle, focus }: {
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
}) {
  const [status, setStatus] = useState<"loading" | "slow" | "ready" | "failed">("loading");
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const markers = useRef(new Map<string, Marker>());
  const meMarker = useRef<Marker | null>(null);
  const data = useRef<any>({ type: "FeatureCollection", features: [] });
  const routeData = useRef<any>({ type: "FeatureCollection", features: [] });
  const circleData = useRef<any>({ type: "FeatureCollection", features: [] });
  const selKey = selection ? `${selection.kind}:${selection.id}` : "";
  const live = useRef({ onSelect, onViewport, selKey });
  live.current = { onSelect, onViewport, selKey };

  const addLayers = (m: MLMap) => {
    if (!m.getSource("points")) {
      m.addSource("points", {
        type: "geojson", data: data.current, cluster: true, clusterRadius: 48, clusterMaxZoom: 15,
        clusterProperties: { joined: ["+", ["case", ["==", ["get", "kind"], "company"], 1, 0]] },
      });
      // Invisible layer so the clustered source loads; the visible pins are HTML markers.
      m.addLayer({ id: "points-hit", type: "circle", source: "points", paint: { "circle-radius": 1, "circle-opacity": 0 } });
    }
    if (!m.getSource("radius")) {
      m.addSource("radius", { type: "geojson", data: circleData.current });
      m.addLayer({ id: "radius-fill", type: "fill", source: "radius", paint: { "fill-color": "#17396d", "fill-opacity": 0.06 } });
      m.addLayer({ id: "radius-line", type: "line", source: "radius", paint: { "line-color": "#17396d", "line-width": 2, "line-dasharray": [2, 2] } });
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
      }
      markers.current.set(key, new maplibregl.Marker({ element: node, anchor: p.cluster ? "center" : "bottom" }).setLngLat([lng, lat]).addTo(m));
    }
    for (const [key, mk] of markers.current) {
      if (!seen.has(key)) { mk.remove(); markers.current.delete(key); }
    }
  };

  useEffect(() => {
    const m = createMap(el.current!, { fullscreen: true, style: styleKey });
    map.current = m;
    setStatus("loading");
    const slow = window.setTimeout(() => setStatus((s) => (s === "loading" ? "slow" : s)), 12000);
    m.once("load", () => { window.clearTimeout(slow); setStatus("ready"); });
    m.on("error", (e: any) => {
      // Style or tile server unreachable before the first draw: say so instead of a blank area.
      if (!m.loaded() && /style|Failed to fetch|NetworkError/i.test(String(e?.error?.message || ""))) setStatus("failed");
    });
    m.on("style.load", () => { addLayers(m); syncMarkers(); });
    m.on("data", (e: any) => { if (e.sourceId === "points" && e.isSourceLoaded) syncMarkers(); });
    m.on("moveend", () => {
      syncMarkers();
      el.current?.classList.toggle("show-labels", m.getZoom() >= 14.5);
      const b = m.getBounds();
      live.current.onViewport([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], m.getZoom());
    });
    const ro = new ResizeObserver(() => m.resize());
    ro.observe(el.current!);
    return () => { window.clearTimeout(slow); ro.disconnect(); markers.current.clear(); m.remove(); map.current = null; };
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
    m.easeTo({
      center: [item.location.lng, item.location.lat],
      zoom: Math.max(m.getZoom(), item.location.precise ? 15.5 : 11),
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
    map.current?.easeTo({ pitch: tilt ? 60 : 0, bearing: tilt ? -17 : 0, duration: 800 });
  }, [tilt]);

  return (
    <>
      <div ref={el} className="map-canvas" role="region" aria-label="Map of companies" />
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
