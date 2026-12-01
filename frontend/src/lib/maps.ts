export interface LatLng {
  lat: number;
  lng: number;
}
export interface MapLocation extends LatLng {
  /** true = the company's own office pin, false = centre of its city */
  precise: boolean;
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
  average_rating: number | null;
  review_count: number;
  internships: { id: string; title: string; slug: string; category: string; work_mode: string; stipend_min: number; stipend_max: number }[];
}

// OpenStreetMap tiles by default. For heavy production traffic point these at a commercial
// tile provider (MapTiler, Stadia, Mapbox...) - see docs/deployment.md.
export const TILE_URL: string = import.meta.env.VITE_MAP_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
export const TILE_ATTRIBUTION: string =
  import.meta.env.VITE_MAP_TILE_ATTRIBUTION || '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

export const INDIA_CENTER: LatLng = { lat: 22.5, lng: 79 };

/** Google Maps directions from the user's current position (Google asks for it) to the company. */
export function directionsUrl(c: { name: string; address?: string; city_name?: string | null; location?: MapLocation | null }) {
  const u = new URL("https://www.google.com/maps/dir/");
  u.searchParams.set("api", "1");
  if (c.location?.precise) {
    u.searchParams.set("destination", `${c.location.lat},${c.location.lng}`);
  } else {
    u.searchParams.set("destination", [c.name, c.address || c.city_name].filter(Boolean).join(", "));
  }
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
