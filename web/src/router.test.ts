import { describe, expect, it } from "vitest";
import { href, parseHash, section } from "./router";

describe("parseHash", () => {
  it("treats an empty hash as the dashboard", () => {
    expect(parseHash("")).toEqual({ name: "dashboard" });
    expect(parseHash("#")).toEqual({ name: "dashboard" });
    expect(parseHash("#/")).toEqual({ name: "dashboard" });
  });

  it("parses the top-level pages", () => {
    expect(parseHash("#/settings")).toEqual({ name: "settings" });
    expect(parseHash("#/status")).toEqual({ name: "status" });
    expect(parseHash("#/usage")).toEqual({ name: "usage" });
  });

  it("ignores a trailing slash", () => {
    expect(parseHash("#/status/")).toEqual({ name: "status" });
  });

  it("parses an appliance page and decodes its name", () => {
    expect(parseHash("#/appliance/Water%20heater")).toEqual({
      name: "appliance",
      params: { name: "Water heater" },
    });
  });

  it("parses the dev component gallery with an optional theme", () => {
    expect(parseHash("#/dev/components")).toEqual({ name: "dev", theme: null });
    expect(parseHash("#/dev/components/dark")).toEqual({ name: "dev", theme: "dark" });
    expect(parseHash("#/dev/components/light")).toEqual({ name: "dev", theme: "light" });
    expect(parseHash("#/dev/components/blue")).toEqual({
      name: "not-found",
      path: "/dev/components/blue",
    });
  });

  it("reports unknown paths as not found", () => {
    expect(parseHash("#/nope")).toEqual({ name: "not-found", path: "/nope" });
  });
});

describe("href", () => {
  it("builds hash links that round-trip through parseHash", () => {
    expect(href({ name: "dashboard" })).toBe("#/");
    expect(href({ name: "status" })).toBe("#/status");
    expect(href({ name: "usage" })).toBe("#/usage");
    const link = href({ name: "appliance", params: { name: "Water heater" } });
    expect(link).toBe("#/appliance/Water%20heater");
    expect(parseHash(link)).toEqual({
      name: "appliance",
      params: { name: "Water heater" },
    });
  });
});

describe("section", () => {
  it("highlights Usage as its own top-level section", () => {
    expect(section({ name: "usage" })).toBe("usage");
  });
});
