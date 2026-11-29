import { beforeEach, describe, expect, it, vi } from "vitest";
import { attemptChunkReloadOnce, installChunkPreloadRecovery } from "@/lib/chunk-recovery";

describe("chunk preload 404 recovery", () => {
  beforeEach(() => {
    sessionStorage.clear();
  });

  it("reloads once on a stale chunk preload failure and prevents infinite reload loops within cooldown", () => {
    const reload = vi.fn();
    const t0 = 1_700_000_000_000;
    expect(attemptChunkReloadOnce(reload, t0)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);

    // Second failure within 30s on same path must not loop
    expect(attemptChunkReloadOnce(reload, t0 + 5_000)).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);

    // After 30s cooldown, recovery is allowed again
    expect(attemptChunkReloadOnce(reload, t0 + 35_000)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
  });

  it("intercepts vite:preloadError and cancels default error when reload triggers", () => {
    const reload = vi.fn();
    const uninstall = installChunkPreloadRecovery(reload);
    try {
      const event = new Event("vite:preloadError", { cancelable: true });
      window.dispatchEvent(event);
      expect(reload).toHaveBeenCalledTimes(1);
      expect(event.defaultPrevented).toBe(true);

      const second = new Event("vite:preloadError", { cancelable: true });
      window.dispatchEvent(second);
      expect(reload).toHaveBeenCalledTimes(1);
      expect(second.defaultPrevented).toBe(false);
    } finally {
      uninstall();
    }
  });
});
