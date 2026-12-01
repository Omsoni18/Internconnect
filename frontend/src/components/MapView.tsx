// Leaflet maps. This module (and Leaflet itself) is only loaded by pages that show a map.
import L from "leaflet";
import "leaflet.markercluster";
import "leaflet/dist/leaflet.css";
import "leaflet.markercluster/dist/MarkerCluster.css";
import { useEffect, useRef } from "react";
import { mediaUrl } from "../lib/api";
import { initials } from "../lib/format";
import { INDIA_CENTER, TILE_ATTRIBUTION, TILE_URL, type LatLng, type MapCompany, type MapLocation } from "../lib/maps";

const esc = (s: string) => s.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]!);

function baseMap(el: HTMLElement, opts: L.MapOptions = {}) {
  const map = L.map(el, { zoomControl: false, attributionControl: true, ...opts }).setView([INDIA_CENTER.lat, INDIA_CENTER.lng], 5);
  L.tileLayer(TILE_URL, { attribution: TILE_ATTRIBUTION, maxZoom: 19 }).addTo(map);
  L.control.zoom({ position: "bottomright" }).addTo(map);
  // Keep tiles correct when the container changes size (panels opening, rotation...).
  const ro = new ResizeObserver(() => map.invalidateSize());
  ro.observe(el);
  map.on("unload", () => ro.disconnect());
  return map;
}

function companyIcon(c: { name: string; logo: string | null; open_count?: number }, active = false) {
  const logo = c.logo ? `<img src="${esc(mediaUrl(c.logo) || "")}" alt="" />` : `<span>${esc(initials(c.name))}</span>`;
  const badge = c.open_count ? `<b class="map-pin-count">${c.open_count}</b>` : "";
  return L.divIcon({
    className: "",
    html: `<div class="map-pin${active ? " active" : ""}">${logo}${badge}</div>`,
    iconSize: [44, 52],
    iconAnchor: [22, 52],
  });
}

const pickerIcon = L.divIcon({ className: "", html: '<div class="map-pin active"><i class="bi bi-building"></i></div>', iconSize: [44, 52], iconAnchor: [22, 52] });

const userIcon = L.divIcon({ className: "", html: '<div class="map-me" aria-label="You are here"></div>', iconSize: [20, 20], iconAnchor: [10, 10] });

// ------------------------------------------------------------------ explore map

export function CompanyMap({ companies, selectedId, onSelect, me, fitKey }: {
  companies: MapCompany[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  me: LatLng | null;
  /** change this to re-fit the map to the current results (e.g. when filters change) */
  fitKey: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const cluster = useRef<L.MarkerClusterGroup | null>(null);
  const markers = useRef(new Map<string, L.Marker>());
  const meMarker = useRef<L.Marker | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    const m = baseMap(el.current!);
    cluster.current = L.markerClusterGroup({
      showCoverageOnHover: false,
      maxClusterRadius: 50,
      spiderfyOnMaxZoom: true,
      iconCreateFunction: (cl) => L.divIcon({
        className: "",
        html: `<div class="map-cluster">${cl.getChildCount()}</div>`,
        iconSize: [42, 42],
      }),
    }).addTo(m);
    map.current = m;
    return () => { m.remove(); map.current = null; markers.current.clear(); };
  }, []);

  // (Re)build markers when the result set changes.
  useEffect(() => {
    const cl = cluster.current!;
    cl.clearLayers();
    markers.current.clear();
    for (const c of companies) {
      const mk = L.marker([c.location.lat, c.location.lng], { icon: companyIcon(c, c.id === selectedId), title: c.name, keyboard: true, riseOnHover: true });
      mk.on("click", () => onSelectRef.current(c.id));
      markers.current.set(c.id, mk);
      cl.addLayer(mk);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companies]);

  // Fit to results when the filters change.
  useEffect(() => {
    const m = map.current!;
    if (!companies.length) return;
    const b = L.latLngBounds(companies.map((c) => [c.location.lat, c.location.lng] as [number, number]));
    if (me) b.extend([me.lat, me.lng]);
    const mobile = window.innerWidth < 992;
    m.fitBounds(b.pad(0.1), mobile
      ? { maxZoom: 13, paddingTopLeft: [24, 150], paddingBottomRight: [24, 90] }
      : { maxZoom: 13, padding: [40, 40] });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitKey]);

  // Highlight and reveal the selected company.
  useEffect(() => {
    markers.current.forEach((mk, id) => {
      const c = companies.find((x) => x.id === id);
      if (c) mk.setIcon(companyIcon(c, id === selectedId));
      mk.setZIndexOffset(id === selectedId ? 1000 : 0);
    });
    const mk = selectedId ? markers.current.get(selectedId) : null;
    if (mk && cluster.current) {
      cluster.current.zoomToShowLayer(mk, () => {
        const m = map.current;
        if (!m) return;
        // On phones the details sheet covers the lower ~60% of the map: keep the pin visible above it.
        const offset = window.innerWidth < 992 ? m.getSize().y * 0.28 : 0;
        const pt = m.project(mk.getLatLng()).add([0, offset]);
        m.panTo(m.unproject(pt), { animate: true });
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  // "You are here" dot.
  useEffect(() => {
    const m = map.current!;
    meMarker.current?.remove();
    meMarker.current = me ? L.marker([me.lat, me.lng], { icon: userIcon, interactive: false, zIndexOffset: 2000 }).addTo(m) : null;
  }, [me]);

  return <div ref={el} className="map-canvas" role="region" aria-label="Map of companies" />;
}

// ------------------------------------------------------------------ single company

export function CompanyPinMap({ company, height = 220 }: { company: { name: string; logo: string | null; location: MapLocation }; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const { lat, lng, precise } = company.location;
    const m = baseMap(el.current!, { scrollWheelZoom: false, dragging: !L.Browser.mobile, tapHold: false } as L.MapOptions);
    m.setView([lat, lng], precise ? 15 : 11);
    if (precise) L.marker([lat, lng], { icon: companyIcon(company, true), title: company.name }).addTo(m);
    else L.circle([lat, lng], { radius: 4000, color: "#17396d", weight: 1, fillColor: "#17396d", fillOpacity: 0.08 }).addTo(m);
    return () => { m.remove(); };
  }, [company]);
  return <div ref={el} className="map-canvas rounded-3" style={{ height }} role="img" aria-label={`Map showing ${company.name}`} />;
}

// ------------------------------------------------------------------ pin picker (company profile)

export function PinPicker({ value, center, onChange }: { value: LatLng | null; center: LatLng | null; onChange: (v: LatLng) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const marker = useRef<L.Marker | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    const m = baseMap(el.current!, { scrollWheelZoom: false } as L.MapOptions);
    const start = value || center;
    if (start) m.setView([start.lat, start.lng], value ? 16 : 12);
    m.on("click", (e: L.LeafletMouseEvent) => onChangeRef.current({ lat: +e.latlng.lat.toFixed(6), lng: +e.latlng.lng.toFixed(6) }));
    map.current = m;
    return () => { m.remove(); map.current = null; marker.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const m = map.current!;
    if (!value) { marker.current?.remove(); marker.current = null; return; }
    if (!marker.current) {
      marker.current = L.marker([value.lat, value.lng], { draggable: true, icon: pickerIcon, title: "Drag to adjust" }).addTo(m);
      marker.current.on("dragend", () => {
        const p = marker.current!.getLatLng();
        onChangeRef.current({ lat: +p.lat.toFixed(6), lng: +p.lng.toFixed(6) });
      });
    } else {
      marker.current.setLatLng([value.lat, value.lng]);
    }
    if (!m.getBounds().pad(-0.1).contains([value.lat, value.lng])) m.setView([value.lat, value.lng], Math.max(m.getZoom(), 15));
  }, [value]);

  // Re-centre on the chosen city while there's no pin yet.
  useEffect(() => {
    if (!value && center && map.current) map.current.setView([center.lat, center.lng], 12);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center?.lat, center?.lng]);

  return <div ref={el} className="map-canvas rounded-3 pin-picker" style={{ height: 300 }} role="application" aria-label="Click the map to place your office pin" />;
}
