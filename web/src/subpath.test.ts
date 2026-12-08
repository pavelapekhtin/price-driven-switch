// @vitest-environment-options {"url": "http://example.test/tibber/#/settings"}
//
// The app is often reached behind a reverse proxy at a subpath (here /tibber/)
// that strips the prefix before FastAPI. Every asset and API request must then
// resolve under the page's own path, never at the host root.
import { afterEach, describe, expect, it, vi } from "vitest";
import html from "../index.html?raw";
import config from "../vite.config";
import { api } from "./api/client";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("served under a subpath", () => {
  it("resolves API requests under the page base", async () => {
    const fetchFn = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => new Response("{}"));
    vi.stubGlobal("fetch", fetchFn);

    await api.get("/api/ui/status");
    await api.get("/api/ui/prices", { query: { day: "today" } });

    const resolved = fetchFn.mock.calls.map(
      ([url]) => new URL(String(url), document.baseURI),
    );
    expect(resolved.map((u) => u.pathname)).toEqual([
      "/tibber/api/ui/status",
      "/tibber/api/ui/prices",
    ]);
    expect(resolved.every((u) => u.host === "example.test")).toBe(true);
  });

  it("builds with relative asset URLs", () => {
    expect(config.base).toBe("./");
  });

  it("has no root-absolute references in index.html besides the Vite entry", () => {
    const absolute = [...html.matchAll(/(?:src|href)="(\/[^"]*)"/g)].map((m) => m[1]);

    // Vite rewrites the entry script to ./assets/... when base is "./".
    expect(absolute).toEqual(["/src/main.ts"]);
  });
});
