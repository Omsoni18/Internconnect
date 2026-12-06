// Distance and area measurement on the map (great-circle maths; no network).
import type { LatLng } from "./maps";

const R = 6371.0088; // mean Earth radius, km
const rad = (d: number) => (d * Math.PI) / 180;

/** Great-circle distance in km. */
export function segmentKm(a: LatLng, b: LatLng) {
  const dLat = rad(b.lat - a.lat);
  const dLng = rad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** Length of a path through the points, in km. */
export function pathKm(points: LatLng[]) {
  let km = 0;
  for (let i = 1; i < points.length; i++) km += segmentKm(points[i - 1], points[i]);
  return km;
}

/** Area of the polygon the points enclose (closed automatically), in km², on a sphere. */
export function polygonAreaKm2(points: LatLng[]) {
  if (points.length < 3) return 0;
  let sum = 0;
  for (let i = 0; i < points.length; i++) {
    const p1 = points[i];
    const p2 = points[(i + 1) % points.length];
    sum += rad(p2.lng - p1.lng) * (2 + Math.sin(rad(p1.lat)) + Math.sin(rad(p2.lat)));
  }
  return Math.abs((sum * R * R) / 2);
}

export function fmtLength(km: number) {
  if (km < 1) return `${Math.round(km * 1000)} m`;
  return `${km < 10 ? km.toFixed(2) : km < 100 ? km.toFixed(1) : Math.round(km).toLocaleString("en-IN")} km`;
}

export function fmtArea(km2: number) {
  if (km2 < 0.01) return `${Math.round(km2 * 1e6).toLocaleString("en-IN")} m²`;
  if (km2 < 1) return `${(km2 * 100).toFixed(2)} hectares`;
  return `${km2 < 100 ? km2.toFixed(2) : Math.round(km2).toLocaleString("en-IN")} km²`;
}

export function fmtCoords(p: LatLng) {
  return `${p.lat.toFixed(6)}, ${p.lng.toFixed(6)}`;
}
