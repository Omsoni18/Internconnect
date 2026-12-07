/** Recent map searches, kept only on this device (localStorage), newest first. "Clear" removes them. */
export interface RecentSearch { name: string; label: string; lat: number; lng: number; type: string; slug?: string; area?: string; osm?: string }

const KEY = "ic-recent-map-searches";
const MAX = 8;

export function loadRecent(): RecentSearch[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => x && typeof x.name === "string" && Number.isFinite(x.lat) && Number.isFinite(x.lng)).slice(0, MAX) : [];
  } catch {
    return [];
  }
}

export function addRecent(list: RecentSearch[], item: RecentSearch): RecentSearch[] {
  const next = [item, ...list.filter((x) => !(x.name === item.name && Math.abs(x.lat - item.lat) < 1e-4 && Math.abs(x.lng - item.lng) < 1e-4))].slice(0, MAX);
  try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* private mode: keep in memory only */ }
  return next;
}

export function clearRecent(): RecentSearch[] {
  try { localStorage.removeItem(KEY); } catch { /* ignore */ }
  return [];
}

/** Companies opened on the map, on this device only. */
const VIEWED = "ic-recently-viewed";
export function loadViewed(): RecentSearch[] {
  try {
    const v = JSON.parse(localStorage.getItem(VIEWED) || "[]");
    return Array.isArray(v) ? v.filter((x) => x && typeof x.name === "string").slice(0, 12) : [];
  } catch {
    return [];
  }
}
export function addViewed(item: RecentSearch) {
  const next = [item, ...loadViewed().filter((x) => x.slug !== item.slug || x.name !== item.name)].slice(0, 12);
  try { localStorage.setItem(VIEWED, JSON.stringify(next)); } catch { /* ignore */ }
}
export function clearViewed() {
  try { localStorage.removeItem(VIEWED); } catch { /* ignore */ }
}
