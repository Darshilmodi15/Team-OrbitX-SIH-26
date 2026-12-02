/**
 * H6: Browser Notification API helper for hidden-tab chat answers.
 *
 * Uses the standard browser Notification API only (no new Web Push plumbing).
 * - Requests permission once after the user's first completed chat.
 * - Fires ONLY when the setting is enabled, permission is granted, the tab is
 *   hidden (`document.hidden === true`), and the answer took > 5 seconds.
 * - Clicking the notification focuses the Matsya tab and closes the alert.
 */

export const BROWSER_CHAT_PREF_KEY = "matsya.browser_chat_notifications.v1";
export const BROWSER_CHAT_PROMPTED_KEY = "matsya.browser_chat_permission_prompted.v1";
export const SLOW_CHAT_THRESHOLD_MS = 5_000;

export function isBrowserNotificationSupported(): boolean {
  return typeof window !== "undefined" && typeof window.Notification === "function";
}

export function getBrowserChatNotificationsEnabled(): boolean {
  try {
    const raw = localStorage.getItem(BROWSER_CHAT_PREF_KEY);
    if (raw === null) return true;
    return raw !== "0" && raw !== "false";
  } catch {
    return true;
  }
}

export function setBrowserChatNotificationsEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(BROWSER_CHAT_PREF_KEY, enabled ? "1" : "0");
  } catch {
    // ignore storage errors in restricted contexts
  }
}

export function getBrowserNotificationPermission(): NotificationPermission | "unsupported" {
  if (!isBrowserNotificationSupported()) return "unsupported";
  return window.Notification.permission;
}

/**
 * Prompts for Notification permission once after the user's first completed chat.
 */
export async function promptNotificationPermissionAfterFirstChat(): Promise<
  NotificationPermission | "unsupported" | "skipped"
> {
  if (!isBrowserNotificationSupported()) return "unsupported";
  if (!getBrowserChatNotificationsEnabled()) return "skipped";

  const current = window.Notification.permission;
  if (current !== "default") {
    try {
      localStorage.setItem(BROWSER_CHAT_PROMPTED_KEY, "1");
    } catch {
      // ignore
    }
    return current;
  }

  try {
    if (localStorage.getItem(BROWSER_CHAT_PROMPTED_KEY) === "1") {
      return "skipped";
    }
    localStorage.setItem(BROWSER_CHAT_PROMPTED_KEY, "1");
  } catch {
    // ignore
  }

  try {
    return await window.Notification.requestPermission();
  } catch {
    return "denied";
  }
}

export interface ChatReadyNotificationOptions {
  answerPreview: string;
  elapsedMs: number;
  title?: string;
}

/**
 * Sends a browser notification only when the tab is hidden, the answer took
 * more than 5 seconds, the user enabled the setting, and permission is granted.
 */
export function notifyChatAnswerReady({
  answerPreview,
  elapsedMs,
  title = "Matsya — Answer ready",
}: ChatReadyNotificationOptions): Notification | null {
  if (!isBrowserNotificationSupported()) return null;
  if (!getBrowserChatNotificationsEnabled()) return null;
  if (window.Notification.permission !== "granted") return null;
  if (typeof document === "undefined" || !document.hidden) return null;
  if (elapsedMs <= SLOW_CHAT_THRESHOLD_MS) return null;

  const cleanBody = answerPreview.replace(/\s+/g, " ").trim();
  const body =
    cleanBody.length > 140
      ? `${cleanBody.slice(0, 137)}...`
      : cleanBody || "Your Matsya assistant reply is ready.";

  try {
    const notif = new window.Notification(title, {
      body,
      icon: "/icons/icon-192.png",
      tag: "matsya-chat-answer",
    });
    notif.onclick = () => {
      try {
        window.focus();
      } catch {
        // ignore focus restriction
      }
      try {
        notif.close();
      } catch {
        // ignore close failure
      }
    };
    return notif;
  } catch {
    return null;
  }
}
