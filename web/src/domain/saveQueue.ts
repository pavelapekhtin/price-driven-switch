// Automatic saving for settings forms: edits request a save, quick edits are
// coalesced into one call after a short delay, and at most one save runs at a
// time. An edit made while a save is in flight triggers one more save when it
// finishes, so the last value always reaches the server and never twice at once.

export type SaveStatus = "idle" | "pending" | "saving" | "saved" | "error";

export interface SaveQueue {
  /** Ask for a save after the delay; restarts the delay. */
  request(): void;
  /** Save now (or right after the save in flight) and wait for it. */
  flush(): Promise<void>;
  /** Cancel a pending save and ignore later results. */
  dispose(): void;
}

export function createSaveQueue(
  save: () => Promise<unknown>,
  {
    delay = 600,
    onstatus,
  }: { delay?: number; onstatus: (status: SaveStatus, error?: unknown) => void },
): SaveQueue {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let running: Promise<void> | null = null;
  let again = false;
  let disposed = false;

  function clear() {
    if (timer !== undefined) clearTimeout(timer);
    timer = undefined;
  }

  // Report a result only when no further save is queued or pending.
  const settled = () => !again && !disposed && timer === undefined;

  async function loop(): Promise<void> {
    do {
      again = false;
      if (disposed) return;
      onstatus("saving");
      try {
        await save();
        if (settled()) onstatus("saved");
      } catch (error) {
        if (settled()) onstatus("error", error);
      }
    } while (again && !disposed);
  }

  function run(): Promise<void> {
    clear();
    if (running) {
      again = true;
      return running;
    }
    running = loop().finally(() => {
      running = null;
    });
    return running;
  }

  return {
    request() {
      if (disposed) return;
      clear();
      onstatus("pending");
      timer = setTimeout(() => void run(), delay);
    },
    flush() {
      return disposed ? Promise.resolve() : run();
    },
    dispose() {
      disposed = true;
      clear();
    },
  };
}
