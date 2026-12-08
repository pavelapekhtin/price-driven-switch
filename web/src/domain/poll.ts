// Run a task on an interval, but only while the tab is visible. Hiding the tab
// stops the timer; showing it again runs the task at once and restarts it.
// Returns a stop function.

export function pollWhileVisible(
  task: () => void,
  intervalMs: number,
  doc: Document = document,
): () => void {
  let timer: ReturnType<typeof setInterval> | undefined;

  const start = () => {
    if (timer === undefined) timer = setInterval(task, intervalMs);
  };
  const halt = () => {
    if (timer !== undefined) clearInterval(timer);
    timer = undefined;
  };
  const onVisibility = () => {
    if (doc.hidden) {
      halt();
    } else if (timer === undefined) {
      task();
      start();
    }
  };

  doc.addEventListener("visibilitychange", onVisibility);
  if (!doc.hidden) start();

  return () => {
    halt();
    doc.removeEventListener("visibilitychange", onVisibility);
  };
}
