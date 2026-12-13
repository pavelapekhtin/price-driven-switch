import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte";
import { tick } from "svelte";
import App from "./App.svelte";
import { axeViolations } from "./axe";
import { strings } from "./strings";

describe("App shell", () => {
  afterEach(() => {
    cleanup();
    window.location.hash = "";
    localStorage.clear();
    delete document.documentElement.dataset.theme;
  });

  it("shows the navigation and the dashboard by default", () => {
    render(App);
    const nav = screen.getByRole("navigation");
    expect(nav).toBeTruthy();
    for (const label of [
      strings.nav.dashboard,
      strings.nav.settings,
      strings.nav.status,
      strings.nav.usage,
    ]) {
      expect(screen.getByRole("link", { name: label })).toBeTruthy();
    }
    expect(
      screen.getByRole("heading", { level: 1, name: strings.pages.dashboard }),
    ).toBeTruthy();
  });

  it("renders the dashboard page on the home route", () => {
    render(App);
    expect(
      screen.getByRole("radiogroup", { name: strings.dashboard.source.label }),
    ).toBeTruthy();
  });

  it("has no axe violations in the shell (nav, theme button, page heading)", async () => {
    const { container } = render(App);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("marks the current page link", () => {
    render(App);
    const link = screen.getByRole("link", { name: strings.nav.dashboard });
    expect(link.getAttribute("aria-current")).toBe("page");
  });

  it("switches page when the hash changes", async () => {
    render(App);
    window.location.hash = "#/status";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await tick();
    expect(
      screen.getByRole("heading", { level: 1, name: strings.pages.status }),
    ).toBeTruthy();
    expect(
      screen.getByRole("link", { name: strings.nav.status }).getAttribute(
        "aria-current",
      ),
    ).toBe("page");
  });

  it("renders the status page on #/status", () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    window.location.hash = "#/status";
    render(App);
    expect(
      screen.getByRole("region", { name: strings.status.connections.title }),
    ).toBeTruthy();
    vi.unstubAllGlobals();
  });

  it("renders the usage page on #/usage", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    try {
      window.location.hash = "#/usage";
      render(App);
      expect(screen.getByRole("heading", { level: 1, name: strings.pages.usage })).toBeTruthy();
      expect(screen.getByRole("link", { name: strings.nav.usage }).getAttribute("aria-current")).toBe(
        "page",
      );
      expect(
        await screen.findByRole("region", { name: strings.usage.capacity.title }),
      ).toBeTruthy();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("offers a back link to the dashboard on sub-pages", async () => {
    window.location.hash = "#/settings";
    render(App);
    const back = screen.getByRole("link", { name: strings.nav.back });
    expect(back.getAttribute("href")).toBe("#/");
  });

  it("renders the settings page on #/settings", async () => {
    window.location.hash = "#/settings";
    render(App);
    expect(await screen.findByText(new RegExp(strings.settings.version))).toBeTruthy();
  });

  it("renders the appliance page for #/appliance/<name>", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("[]", { headers: { "Content-Type": "application/json" } })),
    );
    try {
      window.location.hash = "#/appliance/Sauna";
      render(App);
      expect(screen.getByRole("heading", { level: 1, name: "Sauna" })).toBeTruthy();
      expect(await screen.findByText(strings.appliance.notFound("Sauna"))).toBeTruthy();
      expect(screen.queryByText(strings.placeholder)).toBeNull();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("shows a not-found page for unknown routes", () => {
    window.location.hash = "#/nope";
    render(App);
    expect(
      screen.getByRole("heading", { level: 1, name: strings.pages.notFound }),
    ).toBeTruthy();
  });

  it("shows the dev gallery in both themes side by side", async () => {
    window.location.hash = "#/dev/components";
    render(App);
    const frames = await screen.findAllByTitle(/Component gallery/);
    expect(frames.map((f) => f.getAttribute("src"))).toEqual([
      "#/dev/components/light",
      "#/dev/components/dark",
    ]);
  });

  it("renders a framed gallery in its own theme without the nav", async () => {
    window.location.hash = "#/dev/components/dark";
    render(App);
    expect(
      await screen.findByRole("heading", { level: 1, name: /Component gallery/ }),
    ).toBeTruthy();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(screen.getAllByRole("radiogroup").length).toBeGreaterThan(0);
  });

  it("toggles and persists the theme", async () => {
    render(App);
    const button = screen.getByRole("button", { name: /theme/i });
    await fireEvent.click(button);
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("pds-theme")).toBe("light");
    await fireEvent.click(button);
    expect(document.documentElement.dataset.theme).toBe("dark");
    await fireEvent.click(button);
    expect(document.documentElement.dataset.theme).toBeUndefined();
    expect(localStorage.getItem("pds-theme")).toBeNull();
  });
});
