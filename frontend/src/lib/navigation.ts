/**
 * In-app turn-by-turn navigation maths: where the user is on the chosen route, the next turn, what
 * is left, whether they left the route, and whether they've arrived. Pure functions (no browser
 * APIs), so they are unit-tested in navigation.test.ts.
 *
 * Distances use a local flat-earth projection, accurate to well under 1 % over a city-sized route.
 */
import type { LatLng, Route, RouteStep } from "./maps";

type XY = [number, number];
const M_PER_DEG = 111_320;

function project(lngLat: [number, number], refLat: number): XY {
  return [lngLat[0] * M_PER_DEG * Math.cos((refLat * Math.PI) / 180), lngLat[1] * M_PER_DEG];
}

export interface Track {
  coords: [number, number][]; // [lng, lat]
  /** distance (m) from the start to each vertex */
  cum: number[];
  total: number;
  refLat: number;
  /** distance (m) along the route of each step's manoeuvre */
  stepAt: number[];
  steps: RouteStep[];
  duration_s: number;
}

export interface Snap {
  /** metres from the user to the nearest point on the route */
  offBy: number;
  /** metres travelled along the route at that nearest point */
  along: number;
  point: [number, number];
}

function snapXY(p: XY, pts: XY[], cum: number[]): Snap & { seg: number } {
  let best = { offBy: Infinity, along: 0, seg: 0, point: pts[0] as XY };
  for (let i = 0; i < pts.length - 1; i++) {
    const [ax, ay] = pts[i];
    const [bx, by] = pts[i + 1];
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 ? Math.max(0, Math.min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / len2)) : 0;
    const qx = ax + t * dx;
    const qy = ay + t * dy;
    const d = Math.hypot(p[0] - qx, p[1] - qy);
    if (d < best.offBy) best = { offBy: d, along: cum[i] + t * Math.sqrt(len2), seg: i, point: [qx, qy] };
  }
  return best;
}

export function buildTrack(route: Route): Track {
  const coords = route.geometry.coordinates;
  const refLat = coords.reduce((s, c) => s + c[1], 0) / Math.max(1, coords.length);
  const pts = coords.map((c) => project(c, refLat));
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  // Place each manoeuvre on the route; fall back to adding up step lengths when a location is missing.
  let acc = 0;
  const stepAt = route.steps.map((s) => {
    const at = s.location ? snapXY(project(s.location, refLat), pts, cum).along : acc;
    acc += s.distance_m;
    return at;
  });
  for (let i = 1; i < stepAt.length; i++) stepAt[i] = Math.max(stepAt[i], stepAt[i - 1]);
  return { coords, cum, total: cum[cum.length - 1], refLat, stepAt, steps: route.steps, duration_s: route.duration_s };
}

export function snap(track: Track, at: LatLng): Snap {
  const pts = track.coords.map((c) => project(c, track.refLat));
  const s = snapXY(project([at.lng, at.lat], track.refLat), pts, track.cum);
  const unproject = (xy: XY): [number, number] => [xy[0] / (M_PER_DEG * Math.cos((track.refLat * Math.PI) / 180)), xy[1] / M_PER_DEG];
  return { offBy: s.offBy, along: s.along, point: unproject(s.point as XY) };
}

export interface Progress {
  /** index into track.steps of the next manoeuvre (the arrival step at the end) */
  next: number;
  /** metres to that manoeuvre */
  toNext: number;
  remaining_m: number;
  /** remaining time scaled from the router's own estimate for this route */
  remaining_s: number;
  /** 0..1 */
  fraction: number;
  arrived: boolean;
}

/** Within this many metres of the destination counts as arrived. */
export const ARRIVE_M = 30;

export function progress(track: Track, along: number): Progress {
  const remaining_m = Math.max(0, track.total - along);
  let next = track.stepAt.findIndex((a, i) => i > 0 && a > along + 3);
  if (next < 0) next = track.steps.length - 1;
  const toNext = Math.max(0, track.stepAt[next] - along);
  const fraction = track.total ? Math.min(1, along / track.total) : 1;
  return {
    next, toNext, remaining_m,
    remaining_s: Math.round(track.duration_s * (track.total ? remaining_m / track.total : 0)),
    fraction, arrived: remaining_m <= ARRIVE_M,
  };
}

/** How far off the route counts as "left the route": wider for cars, and never tighter than the GPS accuracy. */
export function offRouteLimit(mode: string, accuracy_m = 0) {
  return Math.max(mode === "car" ? 50 : 30, Math.min(accuracy_m, 80) * 1.5);
}

/** Decide whether to ask for a new route: off the route on two fixes in a row, with a pause between reroutes. */
export function shouldReroute(offBy: number, limit: number, consecutiveOff: number, msSinceLastReroute: number) {
  return offBy > limit && consecutiveOff >= 2 && msSinceLastReroute > 15_000;
}

/** Compass bearing in degrees from a to b. */
export function bearing(a: LatLng, b: LatLng) {
  const r = Math.PI / 180;
  const y = Math.sin((b.lng - a.lng) * r) * Math.cos(b.lat * r);
  const x = Math.cos(a.lat * r) * Math.sin(b.lat * r) - Math.sin(a.lat * r) * Math.cos(b.lat * r) * Math.cos((b.lng - a.lng) * r);
  return ((Math.atan2(y, x) / r) + 360) % 360;
}

/** "In 300 m, turn left onto MG Road" style prompt for the next manoeuvre. */
export function spokenPrompt(step: RouteStep, toNext: number) {
  const dist = toNext >= 1000 ? `${(toNext / 1000).toFixed(1)} kilometres` : `${Math.max(10, Math.round(toNext / 10) * 10)} metres`;
  const what = step.instruction.charAt(0).toLowerCase() + step.instruction.slice(1);
  return step.type === "arrive" ? `In ${dist}, you will arrive at your destination` : `In ${dist}, ${what}`;
}
