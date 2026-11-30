// Fails a Vercel build that would ship with the placeholder API proxy target.
// Proxy mode (recommended): set the backend host in vercel.json via `npm run set-backend -- <url>`.
// Direct mode: set VITE_API_URL in the Vercel project instead.
import { readFileSync } from "node:fs";

const cfg = readFileSync(new URL("../vercel.json", import.meta.url), "utf8");
const placeholder = cfg.includes("YOUR-BACKEND-HOST");
const direct = !!process.env.VITE_API_URL;

if (process.env.VERCEL && placeholder && !direct) {
  console.error(
    "\n✗ vercel.json still proxies /api to YOUR-BACKEND-HOST.\n" +
      "  Run: npm run set-backend -- https://your-api.onrender.com   (then commit vercel.json)\n" +
      "  or set VITE_API_URL in the Vercel project for direct cross-origin mode.\n",
  );
  process.exit(1);
}
console.log(placeholder ? "• vercel.json backend not set (fine for local builds)" : "✓ vercel.json proxies /api to your backend");
