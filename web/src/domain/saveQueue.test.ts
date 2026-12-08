import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createSaveQueue, type SaveStatus } from "./saveQueue";

function deferred() {
  let resolve!: () => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<void>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("save queue", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("coalesces quick edits into one save after the delay", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const statuses: SaveStatus[] = [];
    const queue = createSaveQueue(save, { delay: 500, onstatus: (s) => statuses.push(s) });

    queue.request();
    queue.request();
    await vi.advanceTimersByTimeAsync(300);
    queue.request();
    expect(save).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(500);

    expect(save).toHaveBeenCalledTimes(1);
    expect(statuses.at(-1)).toBe("saved");
    expect(statuses).toContain("pending");
    expect(statuses).toContain("saving");
  });

  it("never runs two saves at once and saves again after an edit in flight", async () => {
    const first = deferred();
    const save = vi
      .fn()
      .mockReturnValueOnce(first.promise)
      .mockResolvedValue(undefined);
    const queue = createSaveQueue(save, { delay: 100, onstatus: () => {} });

    queue.request();
    await vi.advanceTimersByTimeAsync(100);
    expect(save).toHaveBeenCalledTimes(1);

    queue.request();
    queue.request();
    await vi.advanceTimersByTimeAsync(500);
    expect(save).toHaveBeenCalledTimes(1);

    first.resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(save).toHaveBeenCalledTimes(2);
  });

  it("reports a failed save with its error", async () => {
    const save = vi.fn().mockRejectedValue(new Error("boom"));
    const onstatus = vi.fn();
    const queue = createSaveQueue(save, { delay: 10, onstatus });

    queue.request();
    await vi.advanceTimersByTimeAsync(10);

    expect(onstatus).toHaveBeenLastCalledWith("error", expect.any(Error));
  });

  it("saves at once on flush", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const queue = createSaveQueue(save, { delay: 1000, onstatus: () => {} });

    queue.request();
    await queue.flush();

    expect(save).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(2000);
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("does nothing after dispose", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const queue = createSaveQueue(save, { delay: 10, onstatus: () => {} });

    queue.request();
    queue.dispose();
    await vi.advanceTimersByTimeAsync(50);

    expect(save).not.toHaveBeenCalled();
  });
});
