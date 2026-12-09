// Defer browser-only synchronization until after hydration. A route change can
// cancel work before the first frame or run the cleanup returned by that work.
export function afterBrowserPaint(run: () => void | (() => void)): () => void {
  let cleanup: void | (() => void);
  const frame = window.requestAnimationFrame(() => { cleanup = run(); });
  return () => {
    window.cancelAnimationFrame(frame);
    cleanup?.();
  };
}
