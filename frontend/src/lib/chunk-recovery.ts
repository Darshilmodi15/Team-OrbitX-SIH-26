import { lazy, type ComponentType } from "react";

const RELOAD_GUARD_KEY = "matsya.chunk.reload.v1";
const RELOAD_COOLDOWN_MS = 30_000;

function isChunkLoadFailure(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  return /Failed to fetch dynamically imported module|Importing a module script failed|Loading chunk|ChunkLoadError|Unable to preload CSS/i.test(
    `${error.name} ${error.message}`,
  );
}

export function attemptChunkReloadOnce(
  reloadFn: () => void = () => window.location.reload(),
  now: number = Date.now(),
): boolean {
  if (typeof window === "undefined") return false;
  const path = window.location.pathname || "/";
  try {
    const raw = sessionStorage.getItem(RELOAD_GUARD_KEY);
    if (raw) {
      const prev = JSON.parse(raw) as { path?: string; at?: number };
      if (prev.path === path && typeof prev.at === "number" && now - prev.at < RELOAD_COOLDOWN_MS) {
        return false;
      }
    }
    sessionStorage.setItem(RELOAD_GUARD_KEY, JSON.stringify({ path, at: now }));
  } catch {
    // If sessionStorage is blocked, avoid an unguarded reload loop.
    return false;
  }
  reloadFn();
  return true;
}

export function installChunkPreloadRecovery(
  reloadFn?: () => void,
): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = (event: Event) => {
    const reloaded = attemptChunkReloadOnce(reloadFn);
    if (reloaded) {
      event.preventDefault();
    }
  };
  window.addEventListener("vite:preloadError", handler);
  return () => window.removeEventListener("vite:preloadError", handler);
}

export function lazyWithRecovery<T extends ComponentType<any>>(
  importer: () => Promise<{ default: T }>,
) {
  return lazy(async () => {
    try {
      return await importer();
    } catch (error) {
      if (isChunkLoadFailure(error) && attemptChunkReloadOnce()) {
        // Keep Suspense visible while the browser reloads fresh index.html.
        return new Promise<{ default: T }>(() => {});
      }
      throw error;
    }
  });
}
