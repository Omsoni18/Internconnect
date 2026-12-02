import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// In development the Vite server proxies /api and /media to Django, so the browser
// talks to a single origin exactly like production behind Vercel rewrites.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const backend = env.DEV_BACKEND_URL || "http://127.0.0.1:8000";
  return {
    plugins: [react()],
    server: {
      port: 5173,
      allowedHosts: ["fix-workspace-preview-error-frontend-c63fa9e482d571f9.v0.build"],
      proxy: {
        "/api": { target: backend, changeOrigin: true },
        "/media": { target: backend, changeOrigin: true },
      },
    },
    preview: {
      proxy: {
        "/api": { target: backend, changeOrigin: true },
        "/media": { target: backend, changeOrigin: true },
      },
    },
    build: { sourcemap: false, chunkSizeWarningLimit: 900 },
  };
});
