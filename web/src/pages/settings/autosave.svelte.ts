// Reactive wrapper around the save queue for one settings section: edits call
// `request()`, the section shows `status` and `error` through SaveNote.

import { ApiError } from "../../api/client";
import { createSaveQueue, type SaveStatus } from "../../domain/saveQueue";

export interface Autosave {
  readonly status: SaveStatus;
  readonly error: string;
  request(): void;
  flush(): Promise<void>;
  dispose(): void;
}

/** A readable message from a failed request. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    const { detail } = error;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : String(d)))
        .join("; ");
    }
  }
  return error instanceof Error ? error.message : String(error);
}

export function autosave(save: () => Promise<unknown>, delay: number): Autosave {
  let status: SaveStatus = $state("idle");
  let error = $state("");
  const queue = createSaveQueue(save, {
    delay,
    onstatus: (next, cause) => {
      status = next;
      error = next === "error" ? errorText(cause) : "";
    },
  });
  return {
    get status() {
      return status;
    },
    get error() {
      return error;
    },
    request: () => queue.request(),
    flush: () => queue.flush(),
    dispose: () => queue.dispose(),
  };
}
