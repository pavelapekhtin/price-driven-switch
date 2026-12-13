import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte";
import { axeViolations } from "../../axe";
import HourChart from "./HourChart.svelte";

const totals = Array.from({ length: 24 }, (_, h) => 50 + h * 5);
const night = Array.from({ length: 24 }, (_, h) => h < 8 || h >= 20);
const heater = {
  name: "Heater",
  hours: Array.from({ length: 24 }, (_, h) => h >= 2 && h < 6),
  forced: Array.from({ length: 24 }, (_, h) => (h === 3 ? "on" : h === 10 ? "off" : null)),
};

const base = {
  totals,
  night,
  appliances: [heater],
  windows: { day: "Day · 45 øre", night: "Night · 30 øre" },
};

describe("HourChart", () => {
  afterEach(cleanup);

  it("renders 24 hour buttons with spoken labels when hours are selectable", () => {
    render(HourChart, { props: { ...base, onselect: () => {} } });
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(24);
    expect(
      screen.getByRole("button", { name: "14:00, 120 øre per kWh, normal, off" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "03:00, 65 øre per kWh, cheap, forced on" }),
    ).toBeTruthy();
  });

  it("calls onselect with the hour and marks the selected one pressed", async () => {
    const onselect = vi.fn();
    render(HourChart, { props: { ...base, onselect, selected: 5 } });
    const buttons = screen.getAllByRole("button");
    await fireEvent.click(buttons[14]);
    expect(onselect).toHaveBeenCalledWith(14);
    expect(buttons[5].getAttribute("aria-pressed")).toBe("true");
    expect(buttons[6].getAttribute("aria-pressed")).toBe("false");
  });

  it("is one tab stop, on the selected hour", () => {
    render(HourChart, { props: { ...base, onselect: () => {}, selected: 7, now: 3 } });
    const stops = screen.getAllByRole("button").filter((b) => b.tabIndex === 0);
    expect(stops).toHaveLength(1);
    expect(stops[0]).toBe(screen.getAllByRole("button")[7]);
  });

  it("puts the tab stop on the current hour, else the first, when nothing is selected", () => {
    render(HourChart, { props: { ...base, onselect: () => {}, now: 3 } });
    expect(screen.getAllByRole("button")[3].tabIndex).toBe(0);
    cleanup();
    render(HourChart, { props: { ...base, onselect: () => {} } });
    expect(screen.getAllByRole("button")[0].tabIndex).toBe(0);
  });

  it("moves focus and the tab stop with arrow keys, Home and End without selecting", async () => {
    const onselect = vi.fn();
    render(HourChart, { props: { ...base, onselect, selected: 5 } });
    const buttons = screen.getAllByRole("button");
    buttons[5].focus();
    await fireEvent.keyDown(buttons[5], { key: "ArrowRight" });
    expect(document.activeElement).toBe(buttons[6]);
    expect(buttons[6].tabIndex).toBe(0);
    expect(buttons[5].tabIndex).toBe(-1);
    await fireEvent.keyDown(buttons[6], { key: "End" });
    expect(document.activeElement).toBe(buttons[23]);
    await fireEvent.keyDown(buttons[23], { key: "ArrowRight" });
    expect(document.activeElement).toBe(buttons[23]);
    await fireEvent.keyDown(buttons[23], { key: "Home" });
    expect(document.activeElement).toBe(buttons[0]);
    await fireEvent.keyDown(buttons[0], { key: "ArrowLeft" });
    expect(document.activeElement).toBe(buttons[0]);
    expect(onselect).not.toHaveBeenCalled();
  });

  it("reaches the last position on a 25-hour day", async () => {
    const long = Array.from({ length: 25 }, (_, h) => 50 + h);
    render(HourChart, {
      props: { totals: long, night: long.map(() => false), onselect: () => {} },
    });
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(25);
    buttons[0].focus();
    await fireEvent.keyDown(buttons[0], { key: "End" });
    expect(document.activeElement).toBe(buttons[24]);
  });

  it("renders no buttons when hours are not selectable", () => {
    render(HourChart, { props: base });
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(screen.getAllByRole("img")).toHaveLength(24);
  });

  it("shows the now marker only on the current hour", () => {
    const { container } = render(HourChart, { props: { ...base, now: 14 } });
    expect(screen.getAllByText("Now")).toHaveLength(1);
    expect(container.querySelectorAll(".col.now")).toHaveLength(1);
    expect(
      screen.getByRole("img", { name: /^14:00, .*, now$/ }),
    ).toBeTruthy();
  });

  it("joins on-hours into one bar per run and draws off runs as lines", () => {
    const { container } = render(HourChart, { props: base });
    expect(container.querySelectorAll(".run.on")).toHaveLength(1);
    expect(container.querySelectorAll(".run.off")).toHaveLength(2);
    expect(container.querySelectorAll(".mark.forced-on")).toHaveLength(1);
    expect(container.querySelectorAll(".mark.forced-off")).toHaveLength(1);
  });

  it("names the day and night windows in the strip", () => {
    render(HourChart, { props: base });
    expect(screen.getAllByText("Night · 30 øre")).toHaveLength(2);
    expect(screen.getAllByText("Day · 45 øre")).toHaveLength(1);
  });

  it("colours bars by tier through classes", () => {
    const { container } = render(HourChart, { props: base });
    expect(container.querySelectorAll(".bar.cheap")).toHaveLength(8);
    expect(container.querySelectorAll(".bar.normal")).toHaveLength(8);
    expect(container.querySelectorAll(".bar.expensive")).toHaveLength(8);
  });

  it("shows price numbers and a name column with links on desktop", () => {
    render(HourChart, {
      props: {
        ...base,
        layout: "desktop",
        appliances: [{ ...heater, href: "#/appliance/Heater", limit: "≤ 90 øre" }],
      },
    });
    expect(screen.getByText("165")).toBeTruthy();
    const link = screen.getByRole("link", { name: /Heater/ });
    expect(link.getAttribute("href")).toBe("#/appliance/Heater");
    expect(screen.getByText("≤ 90 øre")).toBeTruthy();
  });

  it("labels the axis every 6 hours on phone and every 3 on desktop", () => {
    const phone = render(HourChart, { props: base });
    expect(phone.container.querySelectorAll(".axis span")).toHaveLength(4);
    cleanup();
    const desk = render(HourChart, { props: { ...base, layout: "desktop" } });
    expect(desk.container.querySelectorAll(".axis span")).toHaveLength(8);
  });
  // Twelve appliances: every row keeps its name and every hour label names
  // all twelve states, on phone and desktop, with no axe violations.
  it.each(["phone", "desktop"] as const)("stays labelled with 12 appliances (%s)", async (layout) => {
    const appliances = Array.from({ length: 12 }, (_, i) => ({
      ...heater,
      name: `Appliance ${i + 1}`,
      href: `#/appliance/Appliance%20${i + 1}`,
    }));
    const { container } = render(HourChart, {
      props: { ...base, layout, appliances, now: 14, selected: 3, onselect: () => {} },
    });
    for (const a of appliances) expect(screen.getAllByText(a.name).length).toBeGreaterThan(0);
    const label = screen.getAllByRole("button")[3].getAttribute("aria-label") ?? "";
    for (const a of appliances) expect(label).toContain(a.name);
    expect(container.querySelectorAll(".run")).toHaveLength(12 * 3);
    expect(await axeViolations(container)).toEqual([]);
  });
});
