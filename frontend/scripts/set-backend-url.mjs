// Usage: npm run set-backend -- https://internconnect-api.onrender.com
import { readFileSync, writeFileSync } from "node:fs";

const raw = process.argv[2];
if (!raw || !/^https:\/\/[^/]+\/?$/.test(raw)) {
  console.error("Usage: npm run set-backend -- https://your-api-host (HTTPS origin, no path)");
  process.exit(1);
}
const origin = raw.replace(/\/$/, "");
const file = new URL("../vercel.json", import.meta.url);
const cfg = JSON.parse(readFileSync(file, "utf8"));
for (const r of cfg.rewrites) {
  // Regex sources keep the trailing slash Django's URLs need ("/api/v1/meta/").
  if (r.source === "/api/(.*)") r.destination = `${origin}/api/$1`;
  if (r.source === "/media/(.*)") r.destination = `${origin}/media/$1`;
}
writeFileSync(file, JSON.stringify(cfg, null, 2) + "\n");
console.log(`✓ vercel.json now proxies /api and /media to ${origin}`);
