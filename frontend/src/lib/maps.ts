export interface LatLng {
  lat: number;
  lng: number;
}
export interface MapLocation extends LatLng {
  /** true = the company's own office pin, false = centre of its city */
  precise: boolean;
}

export interface MapListing {
  id: string;
  title: string;
  slug: string;
  kind: "internship" | "job";
  category: string;
  work_mode: string;
  type_label: string;
  pay: string;
  is_paid: boolean;
  branch_name: string | null;
}

export interface MapBranch {
  id: string;
  name: string;
  address: string;
  city_name: string;
  location: MapLocation;
}

export interface MapCompany {
  id: string;
  name: string;
  slug: string;
  logo: string | null;
  tagline: string;
  industry_name: string | null;
  city_name: string | null;
  address: string;
  location: MapLocation;
  open_count: number;
  jobs_count: number;
  internships_count: number;
  average_rating: number | null;
  review_count: number;
  internships: MapListing[];
  branches: MapBranch[];
  photos: string[];
  cover_image: string | null;
}

export interface MapPlace {
  id: string;
  name: string;
  kind: string;
  category: string | null;
  category_slug: string | null;
  city_name: string | null;
  address: string;
  location: MapLocation;
  website?: string;
  my_claim?: { status: string; status_label: string; notes: string } | null;
}

export type Selection = { kind: "company" | "place"; id: string } | null;

// ---------------------------------------------------------------- map styles
// Vector maps from OpenFreeMap (free, no key, commercial use allowed) and Esri World Imagery for
// satellite. Every URL can be replaced from Vercel env vars without touching code.
const env = import.meta.env;
export const MAP_STYLES = {
  streets: env.VITE_MAP_STYLE_STREETS || "https://tiles.openfreemap.org/styles/liberty",
  light: env.VITE_MAP_STYLE_LIGHT || "https://tiles.openfreemap.org/styles/positron",
};
const SAT_TILES: string = env.VITE_MAP_SATELLITE_TILES || "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const SAT_LABELS: string = env.VITE_MAP_SATELLITE_LABELS || "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}";
const SAT_ATTRIBUTION: string = env.VITE_MAP_SATELLITE_ATTRIBUTION || "Imagery &copy; Esri, Maxar, Earthstar Geographics";

export type MapStyleKey = "streets" | "light" | "satellite";

export function styleFor(key: MapStyleKey): string | object {
  if (key !== "satellite") return MAP_STYLES[key];
  return {
    version: 8,
    sources: {
      sat: { type: "raster", tiles: [SAT_TILES], tileSize: 256, maxzoom: 19, attribution: SAT_ATTRIBUTION },
      labels: { type: "raster", tiles: [SAT_LABELS], tileSize: 256, maxzoom: 19 },
    },
    layers: [
      { id: "sat", type: "raster", source: "sat" },
      { id: "labels", type: "raster", source: "labels" },
    ],
  };
}

export const INDIA_CENTER: LatLng = { lat: 22.5, lng: 79 };

/** Google Maps directions to the company (Google asks for the start point if none is given). */
export function directionsUrl(
  c: { name: string; address?: string; city_name?: string | null; location?: MapLocation | null },
  opts: { mode?: "car" | "two_wheeler" | "bike" | "foot" | "transit"; origin?: LatLng | null } = {},
) {
  const u = new URL("https://www.google.com/maps/dir/");
  u.searchParams.set("api", "1");
  if (c.location?.precise) u.searchParams.set("destination", `${c.location.lat},${c.location.lng}`);
  else u.searchParams.set("destination", [c.name, c.address || c.city_name].filter(Boolean).join(", "));
  if (opts.origin) u.searchParams.set("origin", `${opts.origin.lat},${opts.origin.lng}`);
  if (opts.mode) u.searchParams.set("travelmode", { car: "driving", two_wheeler: "two-wheeler", bike: "bicycling", foot: "walking", transit: "transit" }[opts.mode]);
  return u.toString();
}

/** Great-circle distance in km. */
export function distanceKm(a: LatLng, b: LatLng) {
  const R = 6371;
  const rad = (d: number) => (d * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat);
  const dLng = rad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

export function fmtKm(km: number) {
  return km < 1 ? `${Math.round(km * 1000)} m` : km < 20 ? `${km.toFixed(1)} km` : `${Math.round(km)} km`;
}

export function locateMe(): Promise<LatLng> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("Your browser can't share its location."));
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude }),
      (e) => reject(new Error(e.code === e.PERMISSION_DENIED
        ? "Location permission was denied. Allow it in your browser settings to see what's near you."
        : "Couldn't get your location. Try again.")),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  });
}

/** Google Street View at a point (opens Google Maps; no key needed). */
export function streetViewUrl(p: LatLng) {
  return `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${p.lat},${p.lng}`;
}

export function fmtDuration(s: number) {
  const m = Math.round(s / 60);
  if (m < 60) return `${Math.max(m, 1)} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

export interface Route {
  distance_m: number;
  duration_s: number;
  mode: "car" | "two_wheeler" | "bike" | "foot" | "transit";
  attribution?: string;
  live_traffic?: boolean;
  traffic_delay_s?: number;
  geometry: { type: "LineString"; coordinates: [number, number][] };
  steps: { instruction: string; distance_m: number; duration_s: number; type: string; modifier: string; line?: string; line_color?: string; departure_time?: string }[];
}

export interface GeoResult {
  name: string;
  label: string;
  lat: number;
  lng: number;
  type: string;
}
