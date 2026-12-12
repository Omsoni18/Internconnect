/**
 * A photo and a few facts about a place (city, town, village, district, state), from Wikipedia —
 * free, no key, and requests come straight from the browser (Wikipedia allows that with origin=*).
 *
 * To avoid showing the wrong "Dakor" or "Kukshi", small places are matched by location: Wikipedia
 * articles near the point whose title is the place's name. States and big cities are looked up
 * by name and kept only when Wikipedia says they're in India.
 */
import type { LatLng } from "./maps";

export type PlaceInfo = {
  title: string;
  description: string;   // e.g. "City in Gujarat, India"
  extract: string;       // first paragraph
  image: string | null;  // thumbnail URL
  url: string;           // the article
};

const WIKI = "https://en.wikipedia.org";
const cache = new Map<string, Promise<PlaceInfo | null>>();

const norm = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim();

/** At most one letter different (w/v counted the same). */
function close(a: string, b: string) {
  a = a.replace(/w/g, "v"); b = b.replace(/w/g, "v");
  if (a === b) return true;
  if (Math.abs(a.length - b.length) > 1) return false;
  let i = 0, j = 0, edits = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { i++; j++; continue; }
    if (++edits > 1) return false;
    if (a.length > b.length) i++; else if (b.length > a.length) j++; else { i++; j++; }
  }
  return edits + (a.length - i) + (b.length - j) <= 1;
}

async function getJson(url: string) {
  const r = await fetch(url, { headers: { Accept: "application/json" } });
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

async function summary(title: string): Promise<PlaceInfo | null> {
  const s = await getJson(`${WIKI}/api/rest_v1/page/summary/${encodeURIComponent(title.replace(/ /g, "_"))}`);
  if (!s || s.type === "disambiguation" || !s.extract) return null;
  return {
    title: s.title, description: s.description || "", extract: s.extract,
    image: s.thumbnail?.source || s.originalimage?.source || null,
    url: s.content_urls?.desktop?.page || `${WIKI}/wiki/${encodeURIComponent(s.title)}`,
  };
}

/** Articles near the point whose title is the name ("Dakor", "Dakor, Gujarat", "Dakor (town)"). */
async function nearby(name: string, at: LatLng): Promise<string | null> {
  const q = new URLSearchParams({ action: "query", list: "geosearch", gscoord: `${at.lat}|${at.lng}`, gsradius: "10000",
    gslimit: "40", format: "json", origin: "*" });
  const data = await getJson(`${WIKI}/w/api.php?${q}`);
  const want = norm(name);
  const hits: { title: string; dist: number }[] = data?.query?.geosearch || [];
  const base = (t: string) => norm(t.split(/[,(]/)[0]);
  // Exact name first; then a spelling one letter off (Lunawada / Lunavada), nearest first.
  const match = hits.find((h) => base(h.title) === want)
    || (want.length >= 5 ? hits.find((h) => close(base(h.title), want)) : undefined);
  return match?.title || null;
}

export function placeInfo(name: string, at: LatLng, kind = ""): Promise<PlaceInfo | null> {
  const key = `${norm(name)}|${at.lat.toFixed(2)},${at.lng.toFixed(2)}`;
  let p = cache.get(key);
  if (!p) {
    p = (async () => {
      try {
        const title = await nearby(name, at).catch(() => null);
        if (title) return await summary(title);
        // States, districts and big cities: their article's point can be far from the label.
        if (["state", "district", "city", "country"].includes(kind) || !kind) {
          for (const t of [name, `${name} district`]) {
            const s = await summary(t).catch(() => null);
            if (s && /india/i.test(`${s.description} ${s.extract}`)) return s;
          }
        }
        return null;
      } catch { return null; }
    })();
    cache.set(key, p);
  }
  return p;
}
