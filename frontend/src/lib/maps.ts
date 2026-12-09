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
  /** km to the nearest office, when the list was requested with near=. */
  distance_km?: number | null;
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
  dark: env.VITE_MAP_STYLE_DARK || "https://tiles.openfreemap.org/styles/dark",
};
const SAT_TILES: string = env.VITE_MAP_SATELLITE_TILES || "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const SAT_LABELS: string = env.VITE_MAP_SATELLITE_LABELS || "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}";
// Roads drawn over the satellite photo (a "hybrid" view).
const SAT_ROADS: string = env.VITE_MAP_SATELLITE_ROADS || "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}";
const SAT_ATTRIBUTION: string = env.VITE_MAP_SATELLITE_ATTRIBUTION || "Imagery &copy; Esri, Maxar, Earthstar Geographics";

// Elevation for the Terrain layer: Mapzen/Tilezen terrain tiles on AWS Open Data (free, no key).
export const TERRAIN_TILES: string = env.VITE_MAP_TERRAIN_TILES || "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const TERRAIN_ATTRIBUTION = '<a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md" target="_blank" rel="noopener">Terrain: Mapzen, AWS Open Data</a>';

export type MapStyleKey = "streets" | "light" | "dark" | "satellite";

export function styleFor(key: MapStyleKey): string | object {
  if (key !== "satellite") return MAP_STYLES[key];
  return {
    version: 8,
    // Fonts for our own labels (area names) on top of the photo.
    glyphs: env.VITE_MAP_GLYPHS || "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: {
      sat: { type: "raster", tiles: [SAT_TILES], tileSize: 256, maxzoom: 19, attribution: SAT_ATTRIBUTION },
      roads: { type: "raster", tiles: [SAT_ROADS], tileSize: 256, maxzoom: 19 },
      labels: { type: "raster", tiles: [SAT_LABELS], tileSize: 256, maxzoom: 19 },
    },
    layers: [
      { id: "sat", type: "raster", source: "sat" },
      { id: "roads", type: "raster", source: "roads", paint: { "raster-opacity": 0.9 } },
      { id: "labels", type: "raster", source: "labels" },
    ],
  };
}

export const INDIA_CENTER: LatLng = { lat: 22.5, lng: 79 };

export type TravelMode = "car" | "bike" | "foot";

/** Hand the route to a navigation app: on phones the device's own maps app (geo: link, it asks
 * which app to use); elsewhere OpenStreetMap's route planner. No Google services involved. */
export function directionsUrl(
  c: { name: string; address?: string; city_name?: string | null; location?: MapLocation | null },
  opts: { mode?: TravelMode; origin?: LatLng | null } = {},
) {
  const to = c.location;
  if (!to) return `https://www.openstreetmap.org/search?query=${encodeURIComponent([c.name, c.address || c.city_name].filter(Boolean).join(", "))}`;
  if (/Android/i.test(navigator.userAgent)) return `geo:${to.lat},${to.lng}?q=${to.lat},${to.lng}(${encodeURIComponent(c.name)})`;
  if (/iPhone|iPad|iPod/i.test(navigator.userAgent)) {
    const flag = { car: "d", bike: "w", foot: "w" }[opts.mode || "car"];
    return `https://maps.apple.com/?daddr=${to.lat},${to.lng}&dirflg=${flag}${opts.origin ? `&saddr=${opts.origin.lat},${opts.origin.lng}` : ""}`;
  }
  const engine = { car: "fossgis_osrm_car", bike: "fossgis_osrm_bike", foot: "fossgis_osrm_foot" }[opts.mode || "car"];
  return `https://www.openstreetmap.org/directions?engine=${engine}&route=${opts.origin ? `${opts.origin.lat},${opts.origin.lng}` : ""};${to.lat},${to.lng}`;
}

/** Street-level photos of a point, opened in a new tab. Google Street View (best coverage in India)
 * through its public link format, no API key or Google code on our site; Mapillary is the open,
 * community-contributed alternative. */
export function streetViewUrls(at: LatLng) {
  const ll = `${at.lat.toFixed(6)},${at.lng.toFixed(6)}`;
  return {
    google: `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${ll}`,
    mapillary: `https://www.mapillary.com/app/?lat=${at.lat.toFixed(6)}&lng=${at.lng.toFixed(6)}&z=17`,
  };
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

export function fmtDuration(s: number) {
  const m = Math.round(s / 60);
  if (m < 60) return `${Math.max(m, 1)} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

export interface RouteStep { instruction: string; distance_m: number; duration_s: number; type: string; modifier: string; name?: string; location?: [number, number] | null }

export interface Route {
  distance_m: number;
  duration_s: number;
  mode: TravelMode;
  summary?: string;
  geometry: { type: "LineString"; coordinates: [number, number][] };
  steps: RouteStep[];
  alternatives?: Route[];
  /** "fastest" / "shortest", from the router's own numbers; empty when there is only one route */
  labels?: string[];
  main_roads?: string[];
  provider?: string;
}

export interface GeoResult {
  name: string;
  label: string;
  lat: number;
  lng: number;
  type: string;
  /** city / town / village / locality / district / state, when the result is an area */
  area?: string;
  /** OpenStreetMap id (e.g. R1949080): lets the server fetch that exact area's border */
  osm?: string;
}
