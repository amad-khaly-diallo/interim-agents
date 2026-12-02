import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv, type Plugin } from "vite";
import { defineConfig } from "vitest/config";

/**
 * Second line of defence against injected content: the built page may only load its own assets
 * and only talk to the API. Build only (the dev server needs inline scripts for hot reload).
 */
function contentSecurityPolicy(apiBaseUrl: string): Plugin {
  const apiOrigin = apiBaseUrl.startsWith("http") ? ` ${new URL(apiBaseUrl).origin}` : "";
  const policy = [
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "font-src 'self'",
    "img-src 'self'",
    `connect-src 'self'${apiOrigin}`,
    "base-uri 'none'",
    "form-action 'self'",
  ].join("; ");
  return {
    name: "content-security-policy",
    apply: "build",
    transformIndexHtml: () => [
      {
        tag: "meta",
        attrs: { "http-equiv": "Content-Security-Policy", content: policy },
        injectTo: "head-prepend",
      },
    ],
  };
}

export default defineConfig(({ mode }) => {
  // Only VITE_* variables, read from frontend/ (never the project root, which holds secrets).
  const variables = loadEnv(mode, import.meta.dirname, "VITE_");
  return {
    plugins: [
      react(),
      tailwindcss(),
      contentSecurityPolicy(variables.VITE_API_BASE_URL || "http://localhost:8000"),
    ],
    // strictPort: the API's CORS policy only allows http://localhost:5173.
    server: { port: 5173, strictPort: true },
    build: { assetsInlineLimit: 0 },
    test: {
      environment: "jsdom",
      setupFiles: "./src/test/setup.ts",
      restoreMocks: true,
      unstubGlobals: true,
    },
  };
});
