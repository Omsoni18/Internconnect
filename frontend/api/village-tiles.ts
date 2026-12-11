/**
 * Village borders (Survey of India) as vector tiles, served from Vercel's edge instead of the
 * API server: a map view asks for dozens of tiles at once, which would tie up the small API
 * server and make company searches time out.
 *
 *   /tiles/villages/info                  -> {available, tiles, minzoom, maxzoom, attribution}
 *   /tiles/villages/{z}/{x}/{y}.pbf        -> one Mapbox vector tile (layer "villages")
 *
 * (vercel.json rewrites those paths here.) The tiles live in one PMTiles file attached to the
 * repository's "soi-villages" release, built by the "Survey of India borders" GitHub Action; this
 * reads single tiles out of it with HTTP range requests. Responses are cached at the edge.
 * Village borders © Survey of India.
 */
import { FetchSource, PMTiles } from "pmtiles";

export const config = { runtime: "edge" };

const SOURCE = (globalThis as any).process?.env?.VILLAGE_TILES_URL
  || "https://github.com/Omsoni18/Internconnect/releases/download/soi-villages/villages.pmtiles";
const ATTRIBUTION = "Village borders © Survey of India";

let archive: PMTiles | null = null;
const tiles = () => (archive ??= new PMTiles(new FetchSource(SOURCE)));

const json = (body: unknown, maxAge: number) => new Response(JSON.stringify(body), {
  headers: { "Content-Type": "application/json", "Cache-Control": `public, max-age=${maxAge}, s-maxage=${maxAge}` },
});

export default async function handler(req: Request) {
  const q = new URL(req.url).searchParams;
  if (q.has("info")) {
    try {
      const h = await tiles().getHeader();
      const version = `${h.rootDirectoryOffset}-${h.tileDataLength}`;
      return json({ available: true, attribution: ATTRIBUTION, minzoom: h.minZoom, maxzoom: h.maxZoom,
        bounds: [h.minLon, h.minLat, h.maxLon, h.maxLat], version, layer: "villages",
        tiles: `${new URL(req.url).origin}/tiles/villages/{z}/{x}/{y}.pbf?v=${version}` }, 600);
    } catch {
      archive = null;
      return json({ available: false, attribution: ATTRIBUTION }, 120);
    }
  }
  const [z, x, y] = ["z", "x", "y"].map((k) => Number(q.get(k)));
  if (![z, x, y].every(Number.isInteger) || z < 0 || z > 22 || x < 0 || y < 0 || x >= 2 ** z || y >= 2 ** z) {
    return new Response("Bad tile address", { status: 400 });
  }
  try {
    const tile = await tiles().getZxy(z, x, y);
    if (!tile) return new Response(null, { status: 204, headers: { "Cache-Control": "public, max-age=604800, s-maxage=2592000" } });
    return new Response(tile.data, {
      headers: { "Content-Type": "application/x-protobuf", "Cache-Control": "public, max-age=604800, s-maxage=2592000" },
    });
  } catch {
    archive = null; // e.g. the file was replaced by a new monthly build: start again
    return new Response("Village tiles are unavailable right now.", { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
