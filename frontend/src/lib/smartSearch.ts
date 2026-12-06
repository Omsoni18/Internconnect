// "Smart search": turns a plain-English request into the same filters the Internships and Jobs
// pages already use. Rule-based and deterministic: it only ever builds filters, so results always
// come from the database (nothing is invented).
//
//   "Find paid pharmacy internships in Vadodara"   -> internships, category=pharmacy, paid, city=Vadodara
//   "Python internships within 10 km of my location" -> internships, q=python, distance=10, near me
//   "marketing jobs for freshers near me"           -> jobs, q=marketing, experience=fresher, near me

export type SmartQuery = {
  kind: "internship" | "job";
  q: string;
  category: string;           // category slug, or ""
  categoryName: string;
  paid: "" | "paid" | "unpaid";
  workMode: string[];         // onsite / hybrid / remote
  experience: "" | "fresher";
  distance: number | null;    // km, snapped to the search page's choices
  nearMe: boolean;
  place: string;              // a city/town/village name, as typed
  placeMode: "in" | "near" | "";
  startup: boolean;
};

const DISTANCES = [5, 10, 25, 50, 100, 250];
const FILLER = new Set(["find", "show", "me", "search", "for", "list", "get", "any", "all", "some", "the", "a", "an", "please",
  "i", "want", "need", "looking", "look", "which", "are", "is", "there", "with", "that", "offer", "offering", "offers", "provide",
  "providing", "companies", "company", "who", "and", "to", "can", "of", "students", "student", "opportunities", "opening", "openings",
  "positions", "position", "roles", "role", "vacancies", "vacancy", "available", "best", "good", "new", "latest"]);

/** True when the text reads like a request for internships or jobs (not just a company or place name). */
export function looksLikeSmartQuery(text: string) {
  return /\b(internships?|interns?|jobs?|vacanc(y|ies)|openings?|fresher)\b/i.test(text) && text.trim().split(/\s+/).length >= 2;
}

function snapDistance(km: number) {
  return DISTANCES.find((d) => d >= km) ?? 250;
}

export function parseSmartQuery(text: string, categories: { slug: string; name: string }[] = []): SmartQuery {
  let t = ` ${text.toLowerCase().replace(/[?!.,;]+/g, " ").replace(/\s+/g, " ")} `;
  const take = (re: RegExp) => { const m = t.match(re); if (m) t = t.replace(m[0], " "); return m; };
  const out: SmartQuery = { kind: "internship", q: "", category: "", categoryName: "", paid: "", workMode: [], experience: "",
    distance: null, nearMe: false, place: "", placeMode: "", startup: false };

  if (take(/\b(full[- ]time |part[- ]time )?(jobs?|vacanc(y|ies)|careers?|employment)\b/)) out.kind = "job";
  take(/\b(summer |winter )?(internships?|interns?)\b/);

  const dist = take(/\b(?:within|in|under|less than|up to|upto|max(?:imum)?)?\s*(\d{1,3}(?:\.\d+)?)\s*(?:km|kms|kilomet(?:er|re)s?)\b/);
  if (dist) out.distance = snapDistance(parseFloat(dist[1]));
  // "near me" / "my location" / "nearby" (but not "near Vadodara", which is a place below).
  if (take(/\b(?:(?:near|around|close to)\s+(?:me|my (?:current )?location|my place|here)|my (?:current )?location)\b/) || take(/\bnear ?by\b/)) {
    out.nearMe = true;
  }
  if (/\b(unpaid|without stipend|no stipend)\b/.test(t)) { take(/\b(unpaid|without stipend|no stipend)\b/); out.paid = "unpaid"; }
  else if (take(/\b(paid|with stipend|stipend)\b/)) out.paid = "paid";
  if (take(/\b(work from home|wfh|remote|online)\b/)) out.workMode.push("remote");
  if (take(/\bhybrid\b/)) out.workMode.push("hybrid");
  if (take(/\b(on[- ]?site|in[- ]office|offline)\b/)) out.workMode.push("onsite");
  if (take(/\b(for |with )?(freshers?|beginners?|no experience|entry[- ]level|first[- ]year)\b/)) out.experience = "fresher";
  if (take(/\bstart[- ]?ups?\b/)) out.startup = true;

  // A place: "in Vadodara", "near Pune", "around Navi Mumbai", "at Indore" (up to 3 words, last in the sentence).
  const place = take(/\b(in|near|around|at|from|of|close to)\s+([a-z][a-z.\- ]{1,40}?)\s*$/);
  if (place && !/^(india|my|me|the)\b/.test(place[2].trim())) {
    out.place = place[2].trim().replace(/\b\w/g, (c) => c.toUpperCase());
    out.placeMode = place[1] === "in" || place[1] === "at" ? "in" : "near";
  }
  if (out.distance && out.place) out.placeMode = "near";

  // Academic field: longest category name (or its first word) found in what is left.
  const left = ` ${t.replace(/\s+/g, " ").trim()} `;
  const cats = [...categories].sort((a, b) => b.name.length - a.name.length);
  for (const c of cats) {
    const names = [c.name.toLowerCase(), c.name.toLowerCase().split(/[ &/,]+/)[0]].filter((n) => n.length >= 4);
    const hit = names.find((n) => left.includes(` ${n} `) || left.includes(` ${n}s `));
    if (hit) { out.category = c.slug; out.categoryName = c.name; t = left.replace(new RegExp(` ${hit}s? `), " "); break; }
  }

  out.q = t.split(" ").filter((w) => w && !FILLER.has(w) && !/^\d+$/.test(w)).join(" ").trim();
  if (out.distance && !out.place) out.nearMe = true;
  return out;
}

/** Short human summary of what will be searched, e.g. "Paid internships · Python · within 10 km of you". */
export function describeSmartQuery(s: SmartQuery) {
  const parts = [`${s.paid === "paid" ? "Paid " : s.paid === "unpaid" ? "Unpaid " : ""}${s.kind === "job" ? "jobs" : "internships"}`];
  if (s.q) parts.push(`"${s.q}"`);
  if (s.categoryName) parts.push(s.categoryName);
  if (s.experience) parts.push("freshers welcome");
  if (s.workMode.length) parts.push(s.workMode.join(" or "));
  if (s.startup) parts.push("startups");
  if (s.place) parts.push(`${s.placeMode === "in" ? "in" : s.distance ? `within ${s.distance} km of` : "near"} ${s.place}`);
  else if (s.nearMe) parts.push(s.distance ? `within ${s.distance} km of you` : "near you");
  return parts.join(" · ");
}

/** Query-string filters for /internships or /jobs. Place and "near me" are resolved by the caller. */
export function smartQueryParams(s: SmartQuery): Record<string, string | string[]> {
  const p: Record<string, string | string[]> = {};
  const q = [s.q, s.startup ? "startup" : ""].filter(Boolean).join(" ");
  if (q) p.q = q;
  if (s.category) p.category = s.category;
  if (s.paid && s.kind === "internship") p.paid = s.paid;
  if (s.workMode.length) p.work_mode = s.workMode;
  if (s.experience) p.experience = s.experience;
  if (s.distance) p.distance = String(s.distance);
  return p;
}
