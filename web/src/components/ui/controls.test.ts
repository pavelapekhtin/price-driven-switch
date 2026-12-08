import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte";
import Banner from "./Banner.svelte";
import Pill from "./Pill.svelte";
import SegmentedControl from "./SegmentedControl.svelte";
import Skeleton from "./Skeleton.svelte";
import Stepper from "./Stepper.svelte";
import TabSwitch from "./TabSwitch.svelte";
import TierChip from "./TierChip.svelte";
import Toggle from "./Toggle.svelte";

afterEach(cleanup);

describe("Pill", () => {
  it.each([
    ["on", "On"],
    ["off", "Off"],
    ["held", "Held off"],
  ] as const)("shows %s as text", (state, text) => {
    const { container } = render(Pill, { props: { state } });
    expect(screen.getByText(text)).toBeTruthy();
    expect(container.querySelector(`.pill.${state}`)).toBeTruthy();
  });
});

describe("TierChip", () => {
  it("shows the tier as text", () => {
    render(TierChip, { props: { tier: "expensive" } });
    expect(screen.getByText("Expensive")).toBeTruthy();
  });
});

describe("SegmentedControl", () => {
  const options = [
    { value: "spot", label: "Spot" },
    { value: "norgespris", label: "Norgespris" },
    { value: "stromstotte", label: "Strømstøtte" },
  ];

  it("is a labelled radio group with the value checked", () => {
    render(SegmentedControl, { props: { label: "Energy price", options, value: "spot", onchange: () => {} } });
    expect(screen.getByRole("radiogroup", { name: "Energy price" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Spot" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: "Norgespris" }).getAttribute("aria-checked")).toBe("false");
  });

  it("reports clicks and arrow keys", async () => {
    const onchange = vi.fn();
    render(SegmentedControl, { props: { label: "Energy price", options, value: "spot", onchange } });
    await fireEvent.click(screen.getByRole("radio", { name: "Strømstøtte" }));
    expect(onchange).toHaveBeenLastCalledWith("stromstotte");
    await fireEvent.keyDown(screen.getByRole("radio", { name: "Spot" }), { key: "ArrowRight" });
    expect(onchange).toHaveBeenLastCalledWith("norgespris");
    await fireEvent.keyDown(screen.getByRole("radio", { name: "Spot" }), { key: "ArrowLeft" });
    expect(onchange).toHaveBeenLastCalledWith("stromstotte");
  });
});

describe("TabSwitch", () => {
  const tabs = [
    { value: "today", label: "Today" },
    { value: "tomorrow", label: "Tomorrow" },
  ];

  it("is a tablist with the selected tab", async () => {
    const onchange = vi.fn();
    render(TabSwitch, { props: { label: "Day", tabs, value: "today", onchange } });
    expect(screen.getByRole("tablist", { name: "Day" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Today" }).getAttribute("aria-selected")).toBe("true");
    await fireEvent.click(screen.getByRole("tab", { name: "Tomorrow" }));
    expect(onchange).toHaveBeenLastCalledWith("tomorrow");
    await fireEvent.keyDown(screen.getByRole("tab", { name: "Today" }), { key: "ArrowRight" });
    expect(onchange).toHaveBeenLastCalledWith("tomorrow");
  });
});

describe("Stepper", () => {
  it("steps within its bounds", async () => {
    const onchange = vi.fn();
    render(Stepper, { props: { label: "At least", value: 3, min: 0, max: 12, onchange } });
    await fireEvent.click(screen.getByRole("button", { name: "Increase At least" }));
    expect(onchange).toHaveBeenLastCalledWith(4);
    await fireEvent.click(screen.getByRole("button", { name: "Decrease At least" }));
    expect(onchange).toHaveBeenLastCalledWith(2);
    expect(screen.getByText("3")).toBeTruthy();
  });

  it("disables the button at a bound", () => {
    render(Stepper, { props: { label: "At most", value: 12, min: 0, max: 12, onchange: () => {} } });
    expect(
      (screen.getByRole("button", { name: "Increase At most" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("keeps fractional steps clean", async () => {
    const onchange = vi.fn();
    render(Stepper, { props: { label: "Power", value: 0.2, min: 0, max: 10, step: 0.1, onchange } });
    await fireEvent.click(screen.getByRole("button", { name: "Increase Power" }));
    expect(onchange).toHaveBeenLastCalledWith(0.3);
  });
});

describe("Toggle", () => {
  it("is a switch that reports the new state", async () => {
    const onchange = vi.fn();
    render(Toggle, { props: { label: "Power limit", checked: false, onchange } });
    const sw = screen.getByRole("switch", { name: /Power limit/ });
    expect(sw.getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText("Off")).toBeTruthy();
    await fireEvent.click(sw);
    expect(onchange).toHaveBeenLastCalledWith(true);
  });
});

describe("Banner", () => {
  it("shows a warning with text and an action", async () => {
    const onaction = vi.fn();
    render(Banner, {
      props: { title: "Prices may be out of date", message: "Shown from 12:00.", actionLabel: "Retry", onaction },
    });
    const banner = screen.getByRole("status");
    expect(banner.textContent).toContain("Warning");
    expect(banner.textContent).toContain("Prices may be out of date");
    await fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onaction).toHaveBeenCalled();
  });
});

describe("Skeleton", () => {
  it("is hidden from assistive tech unless labelled", () => {
    const { container } = render(Skeleton, { props: { height: "120px" } });
    expect(container.querySelector(".skeleton")?.getAttribute("aria-hidden")).toBe("true");
    cleanup();
    render(Skeleton, { props: { height: "120px", label: "Loading prices" } });
    expect(screen.getByText("Loading prices")).toBeTruthy();
  });
});
