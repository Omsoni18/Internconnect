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
  if (r.source === "/api/:path*") r.destination = `${origin}/api/:path*`;
  if (r.source === "/media/:path*") r.destination = `${origin}/media/:path*`;
}
writeFileSync(file, JSON.stringify(cfg, null, 2) + "\n");
console.log(`✓ vercel.json now proxies /api and /media to ${origin}`);
