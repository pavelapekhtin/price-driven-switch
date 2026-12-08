import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pollWhileVisible } from "./poll";

function setHidden(hidden: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("pollWhileVisible", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("runs every interval while the tab is visible", () => {
    const task = vi.fn();
    const stop = pollWhileVisible(task, 10_000);
    expect(task).toHaveBeenCalledTimes(0);
    vi.advanceTimersByTime(30_000);
    expect(task).toHaveBeenCalledTimes(3);
    stop();
  });

  it("stops while hidden and catches up when visible again", () => {
    const task = vi.fn();
    const stop = pollWhileVisible(task, 10_000);
    setHidden(true);
    vi.advanceTimersByTime(60_000);
    expect(task).toHaveBeenCalledTimes(0);
    setHidden(false);
    expect(task).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(10_000);
    expect(task).toHaveBeenCalledTimes(2);
    stop();
  });

  it("does nothing after stop", () => {
    const task = vi.fn();
    const stop = pollWhileVisible(task, 10_000);
    stop();
    vi.advanceTimersByTime(30_000);
    setHidden(false);
    expect(task).not.toHaveBeenCalled();
  });

  it("does not start a timer when the tab starts hidden", () => {
    Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    const task = vi.fn();
    const stop = pollWhileVisible(task, 10_000);
    vi.advanceTimersByTime(30_000);
    expect(task).not.toHaveBeenCalled();
    stop();
  });
});
