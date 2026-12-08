import { describe, expect, expectTypeOf, it, vi } from "vitest";
import { ApiError, createClient, type Schemas } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  it("requests a relative api/ui/ URL with no host or leading slash", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({ lines: [] }));
    const api = createClient({ fetch: fetchFn });

    await api.get("/api/ui/logs");

    const url = fetchFn.mock.calls[0][0] as string;
    expect(url).toBe("api/ui/logs");
  });

  it("encodes query parameters", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({}));
    const api = createClient({ fetch: fetchFn });

    await api.get("/api/ui/prices", { query: { day: "tomorrow" } });

    expect(fetchFn.mock.calls[0][0]).toBe("api/ui/prices?day=tomorrow");
  });

  it("fills and escapes path parameters", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({}));
    const api = createClient({ fetch: fetchFn });

    await api.delete("/api/ui/settings/appliances/{name}", {
      path: { name: "Water heater" },
    });

    expect(fetchFn.mock.calls[0][0]).toBe(
      "api/ui/settings/appliances/Water%20heater",
    );
    expect(fetchFn.mock.calls[0][1].method).toBe("DELETE");
  });

  it("sends a JSON body on writes", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({}));
    const api = createClient({ fetch: fetchFn });

    await api.post("/api/ui/settings/tibber-token/check", {
      body: { token: "x" },
    });

    const init = fetchFn.mock.calls[0][1];
    expect(init.method).toBe("POST");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ token: "x" });
  });

  it("returns the parsed JSON body", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({ lines: ["a"] }));
    const api = createClient({ fetch: fetchFn });

    const data = await api.get("/api/ui/logs");

    expect(data).toEqual({ lines: ["a"] });
  });

  it("throws ApiError with the status and detail on a non-2xx reply", async () => {
    const fetchFn = vi
      .fn()
      .mockResolvedValue(jsonResponse({ detail: "Unknown appliance" }, 404));
    const api = createClient({ fetch: fetchFn });

    const err = await api
      .get("/api/ui/schedule")
      .then(() => null)
      .catch((e: unknown) => e);

    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(404);
    expect((err as ApiError).detail).toBe("Unknown appliance");
  });

  it("types responses and options from the OpenAPI schema", async () => {
    const fetchFn = vi.fn().mockImplementation(async () => jsonResponse({}));
    const api = createClient({ fetch: fetchFn });

    const status = await api.get("/api/ui/status");
    expectTypeOf(status).toEqualTypeOf<Schemas["StatusResponse"]>();

    // @ts-expect-error a path parameter is required here
    await api.delete("/api/ui/settings/appliances/{name}");
    // @ts-expect-error the body is required on this write
    await api.put("/api/ui/settings/power-limit");
    // @ts-expect-error only "today" or "tomorrow"
    await api.get("/api/ui/prices", { query: { day: "yesterday" } });
    // @ts-expect-error the old unprefixed endpoints are not part of this client
    await api.get("/appliances");
  });

  it("honours a custom relative base", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({}));
    const api = createClient({ fetch: fetchFn, base: "pds/api/ui/" });

    await api.get("/api/ui/status");

    expect(fetchFn.mock.calls[0][0]).toBe("pds/api/ui/status");
  });
});
