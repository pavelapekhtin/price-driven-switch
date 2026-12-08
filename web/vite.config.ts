import { defineConfig } from "vitest/config";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { readFileSync } from "node:fs";

// The app version shown in the UI is the Python package's (pyproject.toml),
// which commitizen bumps on release. A build without the repo root (for
// example a Docker stage that copies only web/) shows "unknown".
function packageVersion(): string {
  try {
    const pyproject = readFileSync(new URL("../pyproject.toml", import.meta.url), "utf8");
    const project = pyproject.split(/^\[project\]$/m)[1]?.split(/^\[/m)[0] ?? "";
    return /^version\s*=\s*"([^"]+)"/m.exec(project)?.[1] ?? "unknown";
  } catch {
    return "unknown";
  }
}

// The API lives on the FastAPI app (:8080). In development Vite proxies every
// /api request there; in production FastAPI serves this build and the API from
// one origin. base "./" keeps asset URLs relative and the client's API URLs
// have no leading slash, so the app also works behind a reverse proxy at a
// subpath (for example /tibber/) that strips the prefix.
// Tests that build dates from local wall-clock strings (and the DST-day ones)
// run in the zone the service is used in, whatever the machine's zone is.
if (process.env.VITEST) process.env.TZ = "Europe/Oslo";

export default defineConfig({
  base: "./",
  plugins: [svelte()],
  define: {
    __APP_VERSION__: JSON.stringify(packageVersion()),
  },
  server: {
    proxy: {
      "/api": "http://localhost:8080",
    },
  },
  resolve: process.env.VITEST ? { conditions: ["browser"] } : undefined,
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.ts"],
  },
});
