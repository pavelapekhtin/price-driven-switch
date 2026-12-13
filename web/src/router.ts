// A small hash router: #/, #/settings, #/status, #/usage, #/appliance/<name>.
// Hash routing needs no server-side fallback, so the built files can be served
// as static assets from any path.

export type Route =
  | { name: "dashboard" }
  | { name: "settings" }
  | { name: "status" }
  | { name: "usage" }
  | { name: "appliance"; params: { name: string } }
  // Dev-only component gallery; App renders it only in `vite` dev builds.
  | { name: "dev"; theme: "light" | "dark" | null }
  | { name: "not-found"; path: string };

export type TopLevel = "dashboard" | "settings" | "status" | "usage";

export function parseHash(hash: string): Route {
  const path = "/" + hash.replace(/^#?\/?/, "").replace(/\/+$/, "");
  if (path === "/") return { name: "dashboard" };
  if (path === "/settings") return { name: "settings" };
  if (path === "/status") return { name: "status" };
  if (path === "/usage") return { name: "usage" };
  const dev = /^\/dev\/components(?:\/(light|dark))?$/.exec(path);
  if (dev) return { name: "dev", theme: (dev[1] as "light" | "dark") ?? null };
  const appliance = /^\/appliance\/([^/]+)$/.exec(path);
  if (appliance) {
    try {
      return {
        name: "appliance",
        params: { name: decodeURIComponent(appliance[1]) },
      };
    } catch {
      // A malformed escape falls through to not-found.
    }
  }
  return { name: "not-found", path };
}

export function href(route: Exclude<Route, { name: "not-found" | "dev" }>): string {
  switch (route.name) {
    case "dashboard":
      return "#/";
    case "appliance":
      return `#/appliance/${encodeURIComponent(route.params.name)}`;
    default:
      return `#/${route.name}`;
  }
}

/** The top-level section a route belongs to, for highlighting the nav. */
export function section(route: Route): TopLevel | null {
  switch (route.name) {
    case "dashboard":
    case "settings":
    case "status":
    case "usage":
      return route.name;
    case "appliance":
      return "settings";
    default:
      return null;
  }
}
